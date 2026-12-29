# Copyright (c) 2014-present PlatformIO <contact@piolabs.com>
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import asyncio
import contextlib
import os
import signal
import subprocess
import threading
import time

import click

from platformio.compat import (
    IS_WINDOWS,
    get_filesystem_encoding,
    get_locale_encoding,
)
from platformio.project.helpers import load_build_metadata
from platformio.test.exception import UnitTestError, UnitTestTimeoutError

# A program can crash or print more after the last test: wait for its exit code
EXITING_TIMEOUT = 5  # seconds
# Firmware never exits: wait only for the last lines of the test summary
SIMULATOR_EXITING_TIMEOUT = 1  # seconds
# A child of the exited program can keep its output open
CLOSING_TIMEOUT = 1  # seconds


class ProgramProcessProtocol(asyncio.SubprocessProtocol):
    def __init__(self, test_runner, exit_future, exiting_timeout):
        self.test_runner = test_runner
        self.exit_future = exit_future
        self.exiting_timeout = exiting_timeout
        self.output_timeout = test_runner.get_test_timeout()
        self._last_output_at = None
        self._output_timer = None
        self._exit_timer = None

    def connection_made(self, _):
        self._last_output_at = time.monotonic()
        if self.output_timeout:
            self._start_output_timer(self.output_timeout)

    def _start_output_timer(self, delay):
        self._output_timer = asyncio.get_running_loop().call_later(
            delay, self._check_output_timeout
        )

    def _check_output_timeout(self):
        if self._exit_timer:  # all tests are done
            return
        delay = self._last_output_at + self.output_timeout - time.monotonic()
        if delay > 0:
            self._start_output_timer(delay)
        else:
            self._stop_testing(UnitTestTimeoutError(self.output_timeout))

    def pipe_data_received(self, _, data):
        if self.exit_future.done():
            return
        self._last_output_at = time.monotonic()
        try:
            data = data.decode(get_locale_encoding() or get_filesystem_encoding())
        except UnicodeDecodeError:
            data = data.decode("latin-1")
        try:
            self.test_runner.on_testing_data_output(data)
        except Exception as exc:  # pylint: disable=broad-except
            # asyncio only logs it, and the program would run on
            self._stop_testing(exc)
            return
        if self.test_runner.test_suite.is_finished():
            self._start_exit_timer(self.exiting_timeout)

    def process_exited(self):
        self._start_exit_timer(CLOSING_TIMEOUT, restart=True)

    def connection_lost(self, _):
        # the program has exited, and all its output is read
        self._stop_testing()

    def _start_exit_timer(self, delay, restart=False):
        if self._exit_timer:
            if not restart:
                return
            self._exit_timer.cancel()
        self._exit_timer = asyncio.get_running_loop().call_later(
            delay, self._stop_testing
        )

    def _stop_testing(self, exc=None):
        if not self.exit_future.done():
            if exc:
                self.exit_future.set_exception(exc)
            else:
                self.exit_future.set_result(True)
        for timer in (self._output_timer, self._exit_timer):
            if timer:
                timer.cancel()


class NativeTestOutputReader:
    def __init__(self, test_runner):
        self.test_runner = test_runner
        self.aio_loop = (
            asyncio.ProactorEventLoop() if IS_WINDOWS else asyncio.new_event_loop()
        )
        asyncio.set_event_loop(self.aio_loop)

    def get_custom_testing_command(self):
        return self.test_runner.project_config.get(
            f"env:{self.test_runner.test_suite.env_name}", "test_testing_command"
        )

    def is_platform_simulator(self):
        return not self.get_custom_testing_command() and self.test_runner.is_simulated()

    def get_testing_command(self):
        custom_testing_command = self.get_custom_testing_command()
        if custom_testing_command:
            return custom_testing_command
        if self.test_runner.is_simulated():
            return self.test_runner.get_simulator_command()
        build_dir = self.test_runner.project_config.get("platformio", "build_dir")
        cmd = [
            os.path.join(
                build_dir,
                self.test_runner.test_suite.env_name,
                "program.exe" if IS_WINDOWS else "program",
            )
        ]
        # if user changed PROGNAME
        if not os.path.exists(cmd[0]):
            build_data = load_build_metadata(
                os.getcwd(), self.test_runner.test_suite.env_name, cache=True
            )
            if build_data:
                cmd[0] = build_data["prog_path"]
        if self.test_runner.options.program_args:
            cmd.extend(self.test_runner.options.program_args)
        return cmd

    async def gather_results(self, command):
        is_platform_simulator = self.is_platform_simulator()
        # A simulator can be started by a script: it gets its own session, to stop it
        # together with its children. A native program stays in the terminal's session.
        with_children = self.test_runner.platform.is_embedded()
        exit_future = self.aio_loop.create_future()
        transport, _ = await self.aio_loop.subprocess_exec(
            lambda: ProgramProcessProtocol(
                self.test_runner,
                exit_future,
                SIMULATOR_EXITING_TIMEOUT if is_platform_simulator else EXITING_TIMEOUT,
            ),
            *command,
            stdin=subprocess.DEVNULL if is_platform_simulator else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=with_children and not IS_WINDOWS,
        )
        if with_children:
            self.stop_on_termination(transport.get_pid())
        try:
            await exit_future
            last_return_code = transport.get_returncode()
        finally:
            if with_children:
                self.kill_process_tree(transport.get_pid())
            transport.close()
            # wait until subprocess will be killed
            start = time.monotonic()
            while (
                time.monotonic() - start < EXITING_TIMEOUT
                and transport.get_returncode() is None
            ):
                await asyncio.sleep(0.1)

        if last_return_code:
            self.raise_for_status(last_return_code)
        if not self.test_runner.test_suite.is_finished():
            self.on_unfinished_testing(is_platform_simulator)

    def on_unfinished_testing(self, is_platform_simulator):
        message = (
            "The test program ended before the test framework reported the end of "
            "testing: some tests may not have run. Use `pio test -v` to see its output."
        )
        test_framework = self.test_runner.project_config.get(
            f"env:{self.test_runner.test_suite.env_name}", "test_framework"
        )
        # a custom runner may not call `test_suite.on_finish()`
        if test_framework == "custom" and not is_platform_simulator:
            click.secho(f"Warning! {message}", fg="yellow", err=True)
            return
        raise UnitTestError(message)

    @staticmethod
    def kill_process_tree(pid):
        if IS_WINDOWS:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            return
        # nothing is left in the group, or only zombies (macOS)
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)

    def stop_on_termination(self, pid):
        """A closed terminal or a CI server ends PlatformIO without cleaning up, and
        the signal does not reach a program in its own session"""
        if IS_WINDOWS or threading.current_thread() is not threading.main_thread():
            return

        def _on_signal(signum):
            self.kill_process_tree(pid)
            signal.signal(signum, signal.SIG_DFL)
            os.kill(os.getpid(), signum)

        for signum in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(signum) == signal.SIG_DFL:
                self.aio_loop.add_signal_handler(signum, _on_signal, signum)

    @staticmethod
    def raise_for_status(return_code):
        try:
            sig = signal.Signals(abs(return_code))
            try:
                signal_description = signal.strsignal(sig)
            except AttributeError:
                signal_description = ""
            raise UnitTestError(
                f"Program received signal {sig.name} ({signal_description})"
            )
        except ValueError as exc:
            raise UnitTestError("Program errored with %d code" % return_code) from exc

    def begin(self):
        task = None
        try:
            task = self.aio_loop.create_task(
                self.gather_results(self.get_testing_command())
            )
            self.aio_loop.run_until_complete(task)
        finally:
            if task and not task.done():  # Ctrl+C
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    self.aio_loop.run_until_complete(task)
            self.aio_loop.run_until_complete(self.aio_loop.shutdown_asyncgens())
            self.aio_loop.close()
