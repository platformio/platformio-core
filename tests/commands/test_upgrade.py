# Copyright (c) 2014-present PlatformIO <contact@platformio.org>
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

# pylint: disable=redefined-outer-name

import subprocess

import pytest

from platformio.commands import upgrade
from platformio.commands.upgrade import cli as cmd_upgrade

PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


@pytest.fixture
def pip_calls(monkeypatch):
    for var in PROXY_VARS:
        monkeypatch.delenv(var, raising=False)
        monkeypatch.delenv(var.lower(), raising=False)
    monkeypatch.setattr(upgrade, "update_core_packages", lambda: True)
    monkeypatch.setattr(upgrade, "get_latest_version", lambda: "99.0.0")
    monkeypatch.setattr(upgrade, "get_pythonexe_path", lambda: "python")
    monkeypatch.setattr(upgrade, "__version__", "6.2.0")
    calls = []

    def _run(args, **_):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, b"PlatformIO Core, version 99.0.0")

    monkeypatch.setattr(subprocess, "run", _run)
    return calls


def test_upgrade_core_and_dependencies_in_one_pip_call(
    clirunner, validate_cliresult, pip_calls
):
    result = clirunner.invoke(cmd_upgrade)
    validate_cliresult(result)
    assert "successfully upgraded to 99.0.0" in result.output
    assert pip_calls == [
        [
            "python",
            "-m",
            "pip",
            "install",
            "--upgrade",
            "--upgrade-strategy",
            "eager",
            "platformio",
        ],
        ["python", "-m", "platformio", "--version"],
    ]


def test_upgrade_to_development_version(clirunner, validate_cliresult, pip_calls):
    validate_cliresult(clirunner.invoke(cmd_upgrade, ["--dev"]))
    assert pip_calls[0][-1] == upgrade.DEVELOP_ZIP_URL


def test_upgrade_adds_socks_support_behind_socks_proxy(
    clirunner, validate_cliresult, pip_calls, monkeypatch
):
    monkeypatch.setenv("HTTPS_PROXY", "socks5://127.0.0.1:1080")
    validate_cliresult(clirunner.invoke(cmd_upgrade))
    assert pip_calls[0][-2:] == ["platformio", "requests[socks]"]


def test_upgrade_ignores_http_proxy(
    clirunner, validate_cliresult, pip_calls, monkeypatch
):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:3128")
    validate_cliresult(clirunner.invoke(cmd_upgrade))
    assert pip_calls[0][-1] == "platformio"


def test_upgrade_up_to_date(clirunner, validate_cliresult, pip_calls, monkeypatch):
    monkeypatch.setattr(upgrade, "get_latest_version", lambda: "6.2.0")
    result = clirunner.invoke(cmd_upgrade)
    validate_cliresult(result)
    assert "You're up-to-date!" in result.output
    assert not pip_calls
