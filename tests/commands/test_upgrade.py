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

# pylint: disable=redefined-outer-name,unused-argument

import os
import subprocess

import pytest

from platformio.commands import upgrade
from platformio.commands.upgrade import cli as cmd_upgrade
from platformio.commands.upgrade import get_latest_version

PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


@pytest.fixture
def pip_calls(monkeypatch):
    for var in PROXY_VARS:
        monkeypatch.delenv(var, raising=False)
        monkeypatch.delenv(var.lower(), raising=False)
    monkeypatch.setattr(upgrade, "update_core_packages", lambda: True)
    monkeypatch.setattr(upgrade, "get_latest_version", lambda *_: "99.0.0")
    monkeypatch.setattr(upgrade, "get_pythonexe_path", lambda: "python")
    monkeypatch.setattr(upgrade, "__version__", "6.2.0")
    calls = []

    def _run(args, **_):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, b"PlatformIO Core, version 99.0.0")

    monkeypatch.setattr(subprocess, "run", _run)
    return calls


@pytest.fixture
def homebrew_install(monkeypatch):
    source_dir = os.path.join(
        "/opt/homebrew", "Cellar", "platformio", "6.2.0", "libexec", "platformio"
    )
    monkeypatch.setattr(upgrade.fs, "get_source_dir", lambda: source_dir)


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
    monkeypatch.setattr(upgrade, "get_latest_version", lambda *_: "6.2.0")
    result = clirunner.invoke(cmd_upgrade)
    validate_cliresult(result)
    assert "You're up-to-date!" in result.output
    assert not pip_calls


def test_upgrade_keeps_development_version_on_develop(
    clirunner, validate_cliresult, pip_calls, monkeypatch
):
    monkeypatch.setattr(upgrade, "__version__", "6.3.0a2")
    validate_cliresult(clirunner.invoke(cmd_upgrade))
    assert pip_calls[0][-1] == upgrade.DEVELOP_ZIP_URL


def test_upgrade_returns_from_development_to_stable(
    clirunner, validate_cliresult, pip_calls, monkeypatch
):
    monkeypatch.setattr(upgrade, "__version__", "6.3.0a2")
    monkeypatch.setattr(upgrade, "VERSION", (6, 3, "0a2"))
    monkeypatch.setattr(upgrade, "get_latest_version", get_latest_version)
    monkeypatch.setattr(upgrade, "get_develop_latest_version", lambda: "6.3.0a2")
    monkeypatch.setattr(upgrade, "get_pypi_latest_version", lambda: "6.2.0")
    validate_cliresult(clirunner.invoke(cmd_upgrade, ["--stable"]))
    # an unpinned "platformio" keeps the newer development version
    assert pip_calls[0][-1] == "platformio==6.2.0"


def test_upgrade_stable_up_to_date(
    clirunner, validate_cliresult, pip_calls, monkeypatch
):
    monkeypatch.setattr(upgrade, "get_latest_version", lambda *_: "6.2.0")
    result = clirunner.invoke(cmd_upgrade, ["--stable"])
    validate_cliresult(result)
    assert "You're up-to-date!" in result.output
    assert not pip_calls


def test_upgrade_dev_and_stable_are_mutually_exclusive(clirunner, pip_calls):
    result = clirunner.invoke(cmd_upgrade, ["--dev", "--stable"])
    assert result.exit_code == 2
    assert "mutually exclusive" in result.output
    assert not pip_calls


@pytest.mark.parametrize(
    "version,options,command",
    [
        ("6.2.0", [], "brew update && brew upgrade platformio"),
        ("6.2.0", ["--stable"], "brew update && brew upgrade platformio"),
        (
            "6.2.0",
            ["--dev"],
            "brew uninstall platformio && brew install --HEAD platformio",
        ),
        ("6.3.0a2", [], "brew upgrade --fetch-HEAD platformio"),
        ("6.3.0a2", ["--dev"], "brew upgrade --fetch-HEAD platformio"),
        (
            "6.3.0a2",
            ["--stable"],
            "brew uninstall platformio && brew install platformio",
        ),
    ],
)
def test_upgrade_leaves_homebrew_install_to_brew(
    clirunner, homebrew_install, pip_calls, monkeypatch, version, options, command
):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    monkeypatch.setattr(upgrade, "__version__", version)
    result = clirunner.invoke(cmd_upgrade, options)
    assert isinstance(result.exception, upgrade.HomebrewManagedError)
    assert str(result.exception).splitlines()[-1] == command
    assert not pip_calls


def test_upgrade_homebrew_up_to_date(
    clirunner, validate_cliresult, homebrew_install, pip_calls, monkeypatch
):
    monkeypatch.setattr(upgrade, "get_latest_version", lambda *_: "6.2.0")
    result = clirunner.invoke(cmd_upgrade)
    validate_cliresult(result)
    assert "You're up-to-date!" in result.output
    assert not pip_calls
