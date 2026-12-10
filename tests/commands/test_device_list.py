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

import os
import sys

import pytest

from platformio import proc
from platformio.compat import IS_WINDOWS
from platformio.device.list import util
from platformio.device.list.command import device_list_cmd
from platformio.exception import MissingZeroconfError

PYTHONEXE = os.path.join("home", "First Last", "penv", "bin", "python")


@pytest.fixture(name="failing_pip")
def fixture_failing_pip(monkeypatch):
    # `None` in sys.modules makes `import zeroconf` raise ImportError
    monkeypatch.setitem(sys.modules, "zeroconf", None)
    monkeypatch.setattr(proc, "get_pythonexe_path", lambda: PYTHONEXE)
    calls = []

    def _fail_with(out="", err=""):
        def _exec_command(args, **_):
            calls.append(args)
            return {"out": out, "err": err, "returncode": 1}

        monkeypatch.setattr(proc, "exec_command", _exec_command)
        return calls

    return _fail_with


def test_mdns_zeroconf_install_fails(clirunner, failing_pip):
    calls = failing_pip(err="pip: no network\n")
    result = clirunner.invoke(device_list_cmd, ["--mdns"])
    assert calls == [[PYTHONEXE, "-m", "pip", "install", "zeroconf"]]
    assert result.exit_code != 0
    assert isinstance(result.exception, MissingZeroconfError)
    message = str(result.exception)
    assert "pip: no network" in message
    # the path with a space stays one argument when pasted into a shell
    quoted = f'"{PYTHONEXE}"' if IS_WINDOWS else f"'{PYTHONEXE}'"
    assert message.endswith(f"{quoted} -m pip install zeroconf")


def test_mdns_zeroconf_install_fails_output_on_stdout(failing_pip):
    failing_pip(out="ERROR: No matching distribution found for zeroconf\n")
    with pytest.raises(MissingZeroconfError) as excinfo:
        util.list_mdns_services()
    assert "No matching distribution found for zeroconf" in str(excinfo.value)


def test_mdns_zeroconf_import_fails_after_install(monkeypatch):
    # pip reports success, but the module still cannot be imported
    monkeypatch.setitem(sys.modules, "zeroconf", None)
    monkeypatch.setattr(proc, "get_pythonexe_path", lambda: PYTHONEXE)
    monkeypatch.setattr(
        proc, "exec_command", lambda *_, **__: {"out": "", "err": "", "returncode": 0}
    )
    with pytest.raises(MissingZeroconfError) as excinfo:
        util.list_mdns_services()
    message = str(excinfo.value)
    assert "import of zeroconf halted" in message
    assert message.endswith("-m pip install zeroconf")


def test_logical_devices_wmic_failure_falls_back_to_fsutil(monkeypatch):
    calls = []

    def _exec_command(args, **_):
        calls.append(args[0])
        if args[0] == "wmic":
            # broken WMI: wmic prints the failure to stderr and exits non-zero
            return {"out": "", "err": "Invalid namespace", "returncode": -2147217408}
        return {"out": "Drives: C:\\ D:\\", "err": "", "returncode": 0}

    monkeypatch.setattr(util, "IS_WINDOWS", True)
    monkeypatch.setattr(proc, "exec_command", _exec_command)
    assert util.list_logical_devices() == [
        {"path": "C:\\", "name": None},
        {"path": "D:\\", "name": None},
    ]
    assert calls == ["wmic", "fsutil"]


def test_logical_devices_wmic_success(monkeypatch):
    out = "Name  VolumeName\nC:    System\nD:\n"
    monkeypatch.setattr(util, "IS_WINDOWS", True)
    monkeypatch.setattr(
        proc,
        "exec_command",
        lambda *_, **__: {"out": out, "err": "", "returncode": 0},
    )
    assert util.list_logical_devices() == [
        {"path": "C:\\", "name": "System"},
        {"path": "D:\\", "name": None},
    ]
