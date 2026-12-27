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

# pylint: disable=unused-argument

import os
import sys

import pytest

from platformio.exception import ReturnErrorCode
from platformio.package.commands.exec import package_exec_cmd
from platformio.util import strip_ansi_codes


def test_pkg_not_installed(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(
        package_exec_cmd,
        ["--", "openocd"],
    )
    with pytest.raises(
        AssertionError,
        match=("Could not find a package with 'openocd' executable file"),
    ):
        validate_cliresult(result)


def test_exec(clirunner, validate_cliresult, fake_registry, monkeypatch):
    # the command changes the environment of its process
    monkeypatch.setattr(os, "environ", os.environ.copy())

    # with install
    result = clirunner.invoke(
        package_exec_cmd,
        ["-p", "platformio/tool-openocd", "--", "openocd.py", "--version"],
        obj=dict(force_click_stream=True),
    )
    validate_cliresult(result)
    output = strip_ansi_codes(result.output)
    assert "Tool Manager: Installing platformio/tool-openocd" in output
    assert "Open On-Chip Debugger" in output

    # find the installed package by its executable; the exit code is passed on
    result = clirunner.invoke(
        package_exec_cmd,
        ["--", "openocd.py", "--test-unrecognized"],
        obj=dict(force_click_stream=True),
    )
    assert isinstance(result.exception, ReturnErrorCode)
    assert "openocd: unrecognized option" in result.output

    # any other program finds the tools of the package in PATH
    result = clirunner.invoke(
        package_exec_cmd,
        ["-p", "tool-openocd", "--", sys.executable, "-c"]
        + ["import os; print(os.environ['PATH'].split(os.pathsep)[0])"],
        obj=dict(force_click_stream=True),
    )
    validate_cliresult(result)
    bin_dir = result.output.strip().splitlines()[-1]
    assert os.path.isfile(os.path.join(bin_dir, "openocd.py"))
