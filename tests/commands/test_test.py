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

import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest

from platformio import proc
from platformio.fs import load_json
from platformio.project.config import ProjectConfig
from platformio.test.cli import cli as pio_test_cmd
from platformio.test.exception import UnitTestError, UnitTestTimeoutError
from platformio.test.helpers import strip_source_prefix
from platformio.test.runners.readers.serial import SerialTestOutputReader
from platformio.test.runners.unity import UnityTestRunner


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
def test_calculator_example(tmp_path: Path):
    junit_output_path = tmp_path / "junit.xml"
    project_dir = tmp_path / "project"
    shutil.copytree(
        os.path.join("examples", "unit-testing", "calculator"), str(project_dir)
    )
    # "host" is for boards, but can't upload to them: its test suites are errored
    (project_dir / "platformio.ini").write_text("""
[env:board]
platform = host
framework = arduino
board = host_one
test_ignore = test_desktop

[env:native]
platform = native
test_ignore = test_embedded
""")
    result = proc.exec_command(
        [
            "platformio",
            "test",
            "-d",
            str(project_dir),
            "--junit-output-path",
            str(junit_output_path),
        ]
    )
    assert result["returncode"] != 0
    # pylint: disable=unsupported-membership-test
    assert all(
        s in (result["err"] + result["out"]) for s in ("ERRORED", "PASSED", "FAILED")
    ), result["out"]

    # test JUnit output
    junit_testsuites = ET.parse(junit_output_path).getroot()
    assert int(junit_testsuites.get("tests")) == 11
    assert int(junit_testsuites.get("errors")) == 2
    assert int(junit_testsuites.get("failures")) == 1
    assert len(junit_testsuites.findall("testsuite")) == 6
    junit_errored_testcase = junit_testsuites.find(
        ".//testcase[@name='board:test_embedded']"
    )
    assert junit_errored_testcase.get("status") == "ERRORED"
    assert junit_errored_testcase.find("error").get("type") == "UnitTestSuiteError"
    junit_failed_testcase = junit_testsuites.find(
        ".//testsuite[@name='native:test_desktop']"
        "/testcase[@name='test_calculator_division']"
    )
    assert junit_failed_testcase.get("status") == "FAILED"
    assert junit_failed_testcase.find("failure").get("message") == "Expected 32 Was 33"


def test_list_tests(clirunner, validate_cliresult, tmp_path: Path):
    json_output_path = tmp_path / "report.json"
    project_dir = tmp_path / "project"
    shutil.copytree(
        os.path.join("examples", "unit-testing", "calculator"), str(project_dir)
    )
    result = clirunner.invoke(
        pio_test_cmd,
        [
            "-d",
            str(project_dir),
            "--list-tests",
            "--json-output-path",
            str(json_output_path),
        ],
    )
    validate_cliresult(result)
    # test JSON
    json_report = load_json(str(json_output_path))
    assert json_report["testcase_nums"] == 0
    assert json_report["failure_nums"] == 0
    assert json_report["skipped_nums"] == 0
    assert len(json_report["test_suites"]) == 6


@pytest.mark.registry
def test_group_and_custom_runner(clirunner, tmp_path: Path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    (project_dir / "platformio.ini").write_text("""
[env:native]
platform = native
test_framework = custom
""")
    test_dir = project_dir / "test"

    # non-test folder, does not start with "test_"
    disabled_dir = test_dir / "disabled"
    disabled_dir.mkdir(parents=True)
    (disabled_dir / "main.c").write_text("""
#include <stdio.h>

int main() {
    printf("Disabled test suite\\n")
}
    """)

    # root
    (test_dir / "my_extra.h").write_text("""
#ifndef MY_EXTRA_H
#define MY_EXTRA_H

#include <stdio.h>

void my_extra_fun(void);
#endif
""")
    (test_dir / "my_extra.c").write_text("""
#include "my_extra.h"

void my_extra_fun(void) {
    printf("Called from my_extra_fun\\n");
}
""")

    # test group
    test_group = test_dir / "group"
    test_group.mkdir(parents=True)
    (test_group / "test_custom_runner.py").write_text("""
import click

from platformio.test.runners.unity import UnityTestRunner

class CustomTestRunner(UnityTestRunner):
    def teardown(self):
        click.echo("CustomTestRunner::TearDown called")
""")

    # test suite
    test_suite_dir = test_group / "test_nested"
    test_include_dir = test_suite_dir / "include"
    test_include_dir.mkdir(parents=True)
    (test_include_dir / "my_nested.h").write_text("""
#define TEST_ONE 1
""")
    (test_suite_dir / "main.c").write_text("""
#include <unity.h>
#include <my_extra.h>
#include <include/my_nested.h>

void setUp(){
    my_extra_fun();
}

void tearDown(void) {
    // clean stuff up here
}

void dummy_test_passed(void) {
    TEST_ASSERT_EQUAL(1, TEST_ONE);
}

void dummy_test_failed(void) {
    TEST_ASSERT_LESS_THAN(10, 15);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(dummy_test_passed);
    RUN_TEST(dummy_test_failed);
    UNITY_END();
}
    """)
    result = clirunner.invoke(
        pio_test_cmd,
        ["-d", str(project_dir), "-e", "native", "--verbose"],
    )
    assert result.exit_code != 0
    assert "2 Tests 1 Failures 0 Ignored" in result.output
    assert "Called from my_extra_fun" in result.output
    assert "CustomTestRunner::TearDown called" in result.output
    assert "Disabled test suite" not in result.output


@pytest.mark.registry
def test_crashed_program(clirunner, tmpdir):
    project_dir = tmpdir.mkdir("project")
    project_dir.join("platformio.ini").write("""
[env:native]
platform = native
""")
    test_dir = project_dir.mkdir("test")
    test_dir.join("test_main.c").write("""
#include <stdio.h>
#include <unity.h>

void setUp(){
    printf("setUp called");
}
void tearDown(){
    printf("tearDown called");
}

void dummy_test(void) {
    TEST_ASSERT_EQUAL(1, 1);
}

int main(int argc, char *argv[]) {
    printf("Address boundary error is %s", argv[-1]);
    UNITY_BEGIN();
    RUN_TEST(dummy_test);
    UNITY_END();
    return 0;
}
""")
    result = clirunner.invoke(
        pio_test_cmd,
        ["-d", str(project_dir), "-e", "native"],
    )
    assert result.exit_code != 0
    assert any(
        s in result.output for s in ("Program received signal", "Program errored with")
    )


@pytest.mark.registry
def test_unity_setup_teardown(clirunner, validate_cliresult, tmpdir):
    project_dir = tmpdir.mkdir("project")
    project_dir.join("platformio.ini").write("""
[env:native]
platform = native
""")
    test_dir = project_dir.mkdir("test")
    test_dir.join("test_main.h").write("""
#include <stdio.h>
#include <unity.h>
    """)
    test_dir.join("test_main.c").write("""
#include "test_main.h"

void setUp(){
    printf("setUp called");
}
void tearDown(){
    printf("tearDown called");
}

void dummy_test(void) {
    TEST_ASSERT_EQUAL(1, 1);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(dummy_test);
    UNITY_END();
}
""")
    result = clirunner.invoke(
        pio_test_cmd,
        ["-d", str(project_dir), "-e", "native"],
    )
    validate_cliresult(result)
    assert all(f in result.output for f in ("setUp called", "tearDown called"))


@pytest.mark.registry
def test_unity_custom_config(clirunner, validate_cliresult, tmp_path: Path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    (project_dir / "platformio.ini").write_text("""
[env:native]
platform = native
""")
    test_dir = project_dir / "test" / "native" / "test_component"
    test_dir.mkdir(parents=True)
    (test_dir.parent / "unity_config.h").write_text("""
#include <stdio.h>

#define CUSTOM_UNITY_CONFIG

#define UNITY_OUTPUT_CHAR(c)    putchar(c)
#define UNITY_OUTPUT_FLUSH()    fflush(stdout)
""")
    (test_dir / "test_main.c").write_text("""
#include <stdio.h>
#include <unity.h>

void setUp(){
#ifdef CUSTOM_UNITY_CONFIG
    printf("Found custom unity_config.h\\n");
#endif
}
void tearDown(){
}

void dummy_test(void) {
    TEST_ASSERT_EQUAL(1, 1);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(dummy_test);
    UNITY_END();
}
""")
    result = clirunner.invoke(
        pio_test_cmd,
        ["-d", str(project_dir), "-e", "native", "--verbose"],
    )
    validate_cliresult(result)
    assert all(f in result.output for f in ("Found custom unity_config", "dummy_test"))


@pytest.mark.parametrize("header", ["zephyr/sys/printk.h", "sys/printk.h"])
def test_unity_zephyr_printk_header(tmp_path: Path, header):
    # Zephyr 3.1 moved its headers to "zephyr/", and later releases dropped the old path
    printk_h = tmp_path / "include" / header
    printk_h.parent.mkdir(parents=True)
    printk_h.write_text("void printk(const char *fmt, ...);\n", encoding="utf8")
    unity_c = tmp_path / "unity_config.c"
    unity_c.write_text(
        UnityTestRunner.UNITY_FRAMEWORK_CONFIG["zephyr"]["code"], encoding="utf8"
    )
    subprocess.run(
        ["gcc", "-Werror", "-fsyntax-only", "-I", tmp_path / "include", unity_c],
        check=True,
    )


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
def test_legacy_unity_custom_transport(clirunner, validate_cliresult, tmpdir):
    project_dir = tmpdir.mkdir("project")
    project_dir.join("platformio.ini").write("""
[env:embedded]
platform = host
board = host_one
test_transport = custom
""")

    test_dir = project_dir.mkdir("test")
    test_dir.join("test_main.c").write("""
#include <unity.h>

void setUp(void) {
    // set stuff up here
}

void tearDown(void) {
    // clean stuff up here
}

void dummy_test(void) {
    TEST_ASSERT_EQUAL(1, 1);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(dummy_test);
    UNITY_END();
}
""")
    test_dir.join("unittest_transport.h").write("""
#ifdef __cplusplus
extern "C" {
#endif

void unittest_uart_begin(){}
void unittest_uart_putchar(char c){}
void unittest_uart_flush(){}
void unittest_uart_end(){}

#ifdef __cplusplus
}
#endif
""")
    result = clirunner.invoke(
        pio_test_cmd,
        [
            "-d",
            str(project_dir),
            "--without-testing",
            "--without-uploading",
        ],
    )
    validate_cliresult(result)


@pytest.mark.skipif(
    sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true",
    reason="skip Github Actions on Windows (MinGW issue)",
)
@pytest.mark.registry
def test_doctest_framework(clirunner, tmp_path: Path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    (project_dir / "platformio.ini").write_text("""
[env:native]
platform = native
test_framework = doctest
""")
    test_dir = project_dir / "test" / "test_dummy"
    test_dir.mkdir(parents=True)
    (test_dir / "test_main.cpp").write_text("""
#define DOCTEST_CONFIG_IMPLEMENT
#include <doctest.h>

TEST_CASE("[math] basic stuff")
{
	CHECK(6 > 5);
	CHECK(6 > 7);
}

TEST_CASE("should be skipped " * doctest::skip())
{
	CHECK(2 > 5);
}

TEST_CASE("vectors can be sized and resized")
{
	std::vector<int> v(5);

	REQUIRE(v.size() == 5);
	REQUIRE(v.capacity() >= 5);

	SUBCASE("adding to the vector increases it's size")
	{
		v.push_back(1);

		CHECK(v.size() == 6);
		CHECK(v.capacity() >= 6);
	}
	SUBCASE("reserving increases just the capacity")
	{
		v.reserve(6);

		CHECK(v.size() == 5);
		CHECK(v.capacity() >= 6);
	}
}

TEST_CASE("WARN level of asserts don't fail the test case")
{
	WARN(0);
	WARN_FALSE(1);
	WARN_EQ(1, 0);
}

TEST_SUITE("scoped test suite")
{
	TEST_CASE("part of scoped")
	{
		FAIL("Error message");
	}

	TEST_CASE("part of scoped 2")
	{
		FAIL("");
	}
}

int main(int argc, char **argv)
{
	doctest::Context context;
	context.setOption("success", true);
	context.setOption("no-exitcode", true);
	context.applyCommandLine(argc, argv);
	return context.run();
}
""")
    junit_output_path = tmp_path / "junit.xml"
    result = clirunner.invoke(
        pio_test_cmd,
        [
            "-d",
            str(project_dir),
            "--junit-output-path",
            str(junit_output_path),
        ],
    )
    assert result.exit_code != 0
    # test JUnit output
    junit_testsuites = ET.parse(junit_output_path).getroot()
    assert int(junit_testsuites.get("tests")) == 8
    assert int(junit_testsuites.get("errors")) == 0
    assert int(junit_testsuites.get("failures")) == 3
    assert len(junit_testsuites.findall("testsuite")) == 1
    junit_failed_testcase = junit_testsuites.find(
        ".//testcase[@name='scoped test suite/part of scoped']"
    )
    assert junit_failed_testcase.get("status") == "FAILED"
    assert junit_failed_testcase.find("failure").get("message") == "Error message"
    assert "TEST SUITE: scoped test suite" in junit_failed_testcase.find("failure").text

    # test program arguments
    json_output_path = tmp_path / "report.json"
    result = clirunner.invoke(
        pio_test_cmd,
        [
            "-d",
            str(project_dir),
            "--json-output-path",
            str(json_output_path),
            "-a",
            "-aa=1",  # fail after the 1 error
        ],
    )
    assert result.exit_code != 0
    assert "1 test cases" in result.output
    # test JSON
    json_report = load_json(str(json_output_path))
    assert json_report["testcase_nums"] == 1
    assert json_report["failure_nums"] == 1


@pytest.mark.skipif(
    sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true",
    reason="skip Github Actions on Windows (MinGW issue)",
)
@pytest.mark.registry
def test_googletest_framework(clirunner, tmp_path: Path):
    project_dir = tmp_path / "project"
    shutil.copytree(
        os.path.join("examples", "unit-testing", "googletest"), str(project_dir)
    )
    junit_output_path = tmp_path / "junit.xml"
    result = clirunner.invoke(
        pio_test_cmd,
        [
            "-d",
            str(project_dir),
            "-e",
            "native",
            "--junit-output-path",
            str(junit_output_path),
        ],
    )
    assert result.exit_code != 0
    # test JUnit output
    junit_testsuites = ET.parse(junit_output_path).getroot()
    assert int(junit_testsuites.get("tests")) == 4
    assert int(junit_testsuites.get("errors")) == 0
    assert int(junit_testsuites.get("failures")) == 1
    assert len(junit_testsuites.findall("testsuite")) == 4
    junit_failed_testcase = junit_testsuites.find(".//testcase[@name='FooTest.Bar']")
    assert junit_failed_testcase.get("status") == "FAILED"
    assert "test_main.cpp" in junit_failed_testcase.get("file")
    assert junit_failed_testcase.get("line") == "26"
    assert junit_failed_testcase.find("failure").get("message") == "Failure"
    assert "Expected equality" in junit_failed_testcase.find("failure").text

    # test program arguments
    json_output_path = tmp_path / "report.json"
    result = clirunner.invoke(
        pio_test_cmd,
        [
            "-d",
            str(project_dir),
            "-e",
            "native",
            "--json-output-path",
            str(json_output_path),
            "-a",
            "--gtest_filter=-FooTest.Bar",
        ],
    )
    assert result.exit_code == 0
    # test JSON
    json_report = load_json(str(json_output_path))
    assert json_report["testcase_nums"] == 3
    assert json_report["failure_nums"] == 0
    assert json_report["skipped_nums"] == 1
    assert len(json_report["test_suites"]) == 4


SIMULATOR_PREFIX = "[13:12:44.5516] [INFO] usart3: [virt: 0.1ms (+0.1ms)] "


@pytest.fixture(name="run_simulator")
def fixture_run_simulator(clirunner, tmp_path: Path):
    """Runs `pio test` with a fake simulator, a Python script, and returns the exit
    code, the output and the JSON report. Nothing is built or uploaded."""

    def _run(script, options="", platform="host"):
        project_dir = tmp_path / "project"
        test_dir = project_dir / "test" / "test_a"
        test_dir.mkdir(parents=True)
        (test_dir / "t.c").write_text("", encoding="utf8")
        (project_dir / "simulator.py").write_text(
            "import sys, time\n"
            "def out(*lines):\n"
            f"    for line in lines: print({SIMULATOR_PREFIX!r} + line, flush=True)\n"
            + script,
            encoding="utf8",
        )
        (project_dir / "platformio.ini").write_text(
            f"[env:sim]\nplatform = {platform}\nboard = host_one\n"
            f"test_testing_command =\n    {sys.executable}\n    simulator.py\n{options}\n",
            encoding="utf8",
        )
        report_path = tmp_path / "report.json"
        result = clirunner.invoke(
            pio_test_cmd,
            [
                "-d",
                str(project_dir),
                "--without-building",
                "--without-uploading",
                "--json-output-path",
                str(report_path),
            ],
        )
        return result.exit_code, result.output, load_json(str(report_path))

    return _run


@pytest.mark.usefixtures("host_platform")
@pytest.mark.parametrize(
    "script", ["", "out('test/test_a/t.c:5:test_one:PASS')"], ids=["none", "half"]
)
def test_program_ends_early(run_simulator, script):
    exit_code, output, report = run_simulator(script)
    assert exit_code != 0
    assert report["test_suites"][0]["status"] == "ERRORED"
    assert "ended before the test framework reported the end" in output


@pytest.mark.usefixtures("host_platform")
def test_custom_runner_without_end(run_simulator, tmp_path: Path):
    test_dir = tmp_path / "project" / "test"
    test_dir.mkdir(parents=True)
    (test_dir / "test_custom_runner.py").write_text(
        """
from platformio.public import TestCase, TestRunnerBase, TestStatus

class CustomTestRunner(TestRunnerBase):
    def on_testing_line_output(self, line):
        self.test_suite.add_case(TestCase(name="one", status=TestStatus.PASSED))
""",
        encoding="utf8",
    )
    exit_code, output, report = run_simulator("out('done')", "test_framework = custom")
    assert exit_code == 0
    assert report["test_suites"][0]["status"] == "PASSED"
    assert "Warning! The test program ended before" in output


@pytest.mark.usefixtures("host_platform")
def test_error_in_custom_runner(run_simulator, tmp_path: Path):
    test_dir = tmp_path / "project" / "test"
    test_dir.mkdir(parents=True)
    (test_dir / "test_custom_runner.py").write_text(
        """
from platformio.public import TestRunnerBase

class CustomTestRunner(TestRunnerBase):
    def on_testing_line_output(self, line):
        raise ValueError("Unknown line")
""",
        encoding="utf8",
    )
    exit_code, output, _ = run_simulator(
        "out('one')\ntime.sleep(60)", "test_framework = custom"
    )
    assert exit_code != 0
    assert "Unknown line" in output


@pytest.mark.usefixtures("host_platform")
def test_output_timeout(run_simulator):
    started_at = time.monotonic()
    exit_code, output, report = run_simulator(
        # the time counts from the last output
        "for _ in range(4):\n"
        "    time.sleep(0.5)\n"
        "    out('test/test_a/t.c:5:test_one:PASS')\n"
        "time.sleep(60)",
        "test_timeout = 1",
    )
    assert 3 <= time.monotonic() - started_at < 30
    assert exit_code != 0
    assert report["test_suites"][0]["testcase_nums"] == 5
    assert report["test_suites"][0]["status"] == "ERRORED"
    assert "`test_timeout`" in output


@pytest.mark.parametrize(
    "option,embedded,timeout",
    [("", True, 30), ("", False, 0), ("0", True, 0), ("5", False, 5)],
)
def test_default_output_timeout(tmp_path: Path, option, embedded, timeout):
    config_path = tmp_path / "platformio.ini"
    config_path.write_text(
        "[env:x]\n" + (f"test_timeout = {option}" if option else ""), encoding="utf8"
    )
    runner = UnityTestRunner.__new__(UnityTestRunner)
    runner.project_config = ProjectConfig(str(config_path))
    runner.test_suite = SimpleNamespace(env_name="x")
    runner.platform = SimpleNamespace(is_embedded=lambda: embedded)
    assert runner.get_test_timeout() == timeout


class SerialRunnerStub:
    def __init__(self, timeout=1):
        self.output = b""
        self.timeout = timeout
        self.options = SimpleNamespace(monitor_rts=None, monitor_dtr=None, no_reset=1)
        self.test_suite = SimpleNamespace(is_finished=lambda: b"END" in self.output)

    def get_test_speed(self):
        return 115200

    def get_test_timeout(self):
        return self.timeout

    def on_testing_data_output(self, data):
        self.output += data


def test_serial_reader(monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        monkeypatch.setattr(
            SerialTestOutputReader,
            "resolve_test_port",
            lambda _: f"socket://127.0.0.1:{port}",
        )
        # connections wait in the backlog of the server
        runner = SerialRunnerStub()
        with pytest.raises(UnitTestTimeoutError, match="test_timeout"):
            SerialTestOutputReader(runner).begin()
        server.accept()[0].close()

        reader_done = threading.Event()

        def _send():
            with server.accept()[0] as conn:
                for chunk in (b"one", b"two", b"END"):
                    time.sleep(0.6)
                    conn.sendall(chunk)
                reader_done.wait(10)

        thread = threading.Thread(target=_send)
        thread.start()
        SerialTestOutputReader(runner).begin()
        reader_done.set()
        thread.join()
        assert runner.output == b"onetwoEND"

    # nothing listens on this port any more
    with pytest.raises(UnitTestError, match="Could not open port"):
        SerialTestOutputReader(runner).begin()


@pytest.mark.usefixtures("host_platform")
def test_unity_source_after_prefix(run_simulator):
    exit_code, output, report = run_simulator(
        "out('test/test_a/t.c:5:test_one:PASS', 'missing.c:7:test_two:PASS',"
        " '2 Tests 0 Failures 0 Ignored')"
    )
    assert exit_code == 0
    assert "\ntest/test_a/t.c:5: test_one" in output
    cases = report["test_suites"][0]["test_cases"]
    assert cases[0]["source"] == {"file": "test/test_a/t.c", "line": 5}
    assert cases[1]["name"] == "test_two"


def test_strip_source_prefix(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    test_dir = tmp_path / "my dir"
    test_dir.mkdir()
    (test_dir / "t.c").write_text("", encoding="utf8")
    assert strip_source_prefix(" 0.1ms] my dir/t.c") == "my dir/t.c"
    assert strip_source_prefix("my dir/t.c") == "my dir/t.c"
    assert strip_source_prefix(f"a b {test_dir / 't.c'}") == str(test_dir / "t.c")
    assert strip_source_prefix("any dir/missing.c") == "any dir/missing.c"
    match = UnityTestRunner.TESTCASE_PARSE_RE.search(r"uart: C:\a b\t.c:5:one:PASS")
    assert match.group("source_file") == r"C:\a b\t.c"


@pytest.mark.usefixtures("host_platform")
def test_googletest_after_prefix(run_simulator):
    exit_code, _, report = run_simulator(
        "out('[ RUN      ] Foo.A', '[       OK ] Foo.A (0 ms)',"
        " '[ RUN      ] Foo.B', 'test/test_a/t.c:3: Failure',"
        " '[  FAILED  ] Foo.B (0 ms)',"
        " '[----------] Global test environment tear-down')",
        "test_framework = googletest",
    )
    assert exit_code != 0
    passed, failed = report["test_suites"][0]["test_cases"]
    assert (passed["name"], passed["status"]) == ("Foo.A", "PASSED")
    assert not passed["source"]
    assert (failed["name"], failed["status"]) == ("Foo.B", "FAILED")
    assert failed["source"] == {"file": "test/test_a/t.c", "line": 3}


@pytest.mark.usefixtures("host_platform")
def test_googletest_without_tests(run_simulator):
    exit_code, _, report = run_simulator(
        "out('[==========] 0 tests from 0 test suites ran. (0 ms total)')",
        "test_framework = googletest",
    )
    assert exit_code == 0
    assert report["test_suites"][0]["status"] == "SKIPPED"


@pytest.mark.usefixtures("host_platform")
def test_doctest_unknown_failure(run_simulator):
    exit_code, output, _ = run_simulator(
        "out('=' * 79, 't.c:3:', 'TEST CASE:  a', '',"
        " 't.c:3: ERROR: CHECK( 1 == 2 ) is NOT correct!', '=' * 79,"
        " '[doctest] Status: FAILURE!')\ntime.sleep(60)",
        "test_framework = doctest",
    )
    assert exit_code != 0
    assert "doctest reported a failure" in output


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("host_platform")
@pytest.mark.parametrize("signum", ["SIGINT", "SIGTERM", None])
def test_simulator_does_not_stay(tmp_path: Path, signum):
    # the simulator is a child of a wrapper script, and ignores Ctrl+C
    (tmp_path / "test" / "test_a").mkdir(parents=True)
    (tmp_path / "wrapper.py").write_text(
        "import subprocess, sys\nsubprocess.run([sys.executable, 'simulator.py'])",
        encoding="utf8",
    )
    end = "" if signum else "print('0 Tests 0 Failures 0 Ignored', flush=True)\n"
    (tmp_path / "simulator.py").write_text(
        "import os, signal, time\n"
        "signal.signal(signal.SIGINT, signal.SIG_IGN)\n"
        f"open('tmp', 'w').write(str(os.getpid()))\nos.rename('tmp', 'pid')\n{end}"
        "time.sleep(120)",
        encoding="utf8",
    )
    (tmp_path / "platformio.ini").write_text(
        "[env:sim]\nplatform = host\nboard = host_one\n"
        f"test_testing_command =\n    {sys.executable}\n    wrapper.py\n",
        encoding="utf8",
    )
    with subprocess.Popen(
        [sys.executable, "-m", "platformio", "test"]
        + ["--without-building", "--without-uploading"],
        cwd=tmp_path,
    ) as process:
        pid_path = tmp_path / "pid"
        deadline = time.monotonic() + 60
        while not pid_path.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        if signum:
            time.sleep(0.5)
            process.send_signal(getattr(signal, signum))
        return_code = process.wait(60)
    assert bool(return_code) == bool(signum)
    time.sleep(0.5)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_path.read_text(encoding="utf8")), 0)


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
@pytest.mark.parametrize("custom_command", [False, True])
def test_platform_simulator(
    clirunner, validate_cliresult, tmp_path: Path, custom_command
):
    test_dir = tmp_path / "test" / "test_a"
    test_dir.mkdir(parents=True)
    (test_dir / "unity_config.h").write_text(
        "#include <stdio.h>\n#define UNITY_OUTPUT_CHAR(c) putchar(c)\n",
        encoding="utf8",
    )
    (test_dir / "t.c").write_text(
        """
#include <unity.h>
void setUp(void) {}
void tearDown(void) {}
void test_one(void) { TEST_ASSERT_EQUAL(1, 1); }
int main(void) { UNITY_BEGIN(); RUN_TEST(test_one); return UNITY_END(); }
""",
        encoding="utf8",
    )
    # runs the program, and like a real simulator does not end by itself
    (tmp_path / "simulator.py").write_text(
        "import subprocess, sys, time\n"
        "print(sys.argv[1:], flush=True)\n"
        "subprocess.run(sys.argv[1:2], check=True)\n"
        "time.sleep(120)",
        encoding="utf8",
    )
    (tmp_path / "custom.py").write_text(
        "print('t.c:1:test_custom:PASS')\nprint('1 Tests 0 Failures 0 Ignored')",
        encoding="utf8",
    )
    (tmp_path / "rename.py").write_text(
        "Import('env')\nenv.Replace(PROGNAME='renamed')", encoding="utf8"
    )
    # the "host" platform has no "upload" target: an upload would be an error
    (tmp_path / "platformio.ini").write_text(
        "[env:sim]\nplatform = host\nboard = host_one\n"
        "upload_protocol = simulator\nextra_scripts = pre:rename.py\n"
        + (
            f"test_testing_command =\n    {sys.executable}\n    custom.py\n"
            if custom_command
            else ""
        ),
        encoding="utf8",
    )
    result = clirunner.invoke(pio_test_cmd, ["-d", str(tmp_path), "-vv"])
    validate_cliresult(result)
    assert "Uploading" not in result.output
    assert "Checking size" in result.output
    if custom_command:
        assert "test_custom:PASS" in result.output
    else:
        assert "test_one:PASS" in result.output
        assert os.path.join(".pio", "build", "sim", "renamed") in result.output


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
def test_platform_simulator_installed_by_build(
    clirunner, validate_cliresult, tmp_path: Path
):
    package_dir = tmp_path / "tool-host-simulator"
    package_dir.mkdir()
    (package_dir / "package.json").write_text(
        '{"name": "tool-host-simulator", "version": "1.0.0"}', encoding="utf8"
    )
    (package_dir / "simulator.py").write_text(
        "print('t.c:1:test_one:PASS')\nprint('1 Tests 0 Failures 0 Ignored')",
        encoding="utf8",
    )
    project_dir = tmp_path / "project"
    test_dir = project_dir / "test" / "test_a"
    test_dir.mkdir(parents=True)
    (test_dir / "t.c").write_text("int main(void) { return 0; }", encoding="utf8")
    (test_dir / "unity_config.h").write_text("", encoding="utf8")
    (project_dir / "platformio.ini").write_text(
        "[env:sim]\nplatform = host\nboard = host_one\n"
        "upload_protocol = packaged-simulator\n"
        f"platform_packages = tool-host-simulator @ file://{package_dir}\n",
        encoding="utf8",
    )
    result = clirunner.invoke(pio_test_cmd, ["-d", str(project_dir), "-v"])
    validate_cliresult(result)
    assert "tool-host-simulator@1.0.0 has been installed" in result.output
    assert "test_one:PASS" in result.output
