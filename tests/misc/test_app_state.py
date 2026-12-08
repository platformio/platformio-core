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

import json
import os
import stat
import subprocess
import sys
import time

import pytest

from platformio import app, exception, fs
from platformio.compat import IS_WINDOWS

WRITER_SCRIPT = """
import sys, time
from platformio import app
path, seconds = sys.argv[1], float(sys.argv[2])
end = time.time() + seconds
n = 0
while time.time() < end:
    with app.State(path, lock=True) as state:
        state["n"] = n
    n += 1
"""


def _write_state(path, data):
    with open(path, mode="w", encoding="utf8") as fp:
        json.dump(data, fp)


def _list_temp_files(path):
    return [
        name
        for name in os.listdir(os.path.dirname(path))
        if name.startswith(os.path.basename(path) + ".") and not name.endswith(".lock")
    ]


def test_concurrent_reader_sees_complete_state(tmp_path):
    path = str(tmp_path / "appstate.json")
    # a large state makes a write slow enough for a reader to land in it
    _write_state(path, {"account": {"auth": "token"}, "pad": "x" * 200 * 1024})
    with subprocess.Popen([sys.executable, "-c", WRITER_SCRIPT, path, "2"]) as writer:
        reads = missing = 0
        end = time.time() + 1.5
        while time.time() < end:
            with app.State(path) as state:
                reads += 1
                if "account" not in state:
                    missing += 1
            # leave the writer a window: on Windows it can't replace an open file
            time.sleep(0.001)
        assert writer.wait() == 0
    assert reads > 0
    assert missing == 0, "%d of %d reads saw an incomplete state" % (missing, reads)
    with app.State(path) as state:
        assert state["n"] > 0


def test_failed_serialization_keeps_previous_state(tmp_path):
    path = str(tmp_path / "appstate.json")
    _write_state(path, {"account": "old"})
    with pytest.raises(TypeError):
        with app.State(path, lock=True) as state:
            state["bad"] = object()
    with app.State(path) as state:
        assert state.as_dict() == {"account": "old"}
    assert not _list_temp_files(path)


def test_failed_replace_keeps_previous_state(tmp_path, monkeypatch):
    path = str(tmp_path / "appstate.json")
    _write_state(path, {"account": "old"})

    def _failing_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", _failing_replace)
    with pytest.raises(exception.HomeDirPermissionsError):
        with app.State(path, lock=True) as state:
            state["account"] = "new"
    monkeypatch.undo()
    with app.State(path) as state:
        assert state.as_dict() == {"account": "old"}
    assert not _list_temp_files(path)


def test_write_creates_missing_file(tmp_path):
    path = str(tmp_path / "appstate.json")
    with app.State(path, lock=True) as state:
        state["key"] = "value"
    with app.State(path) as state:
        assert state.as_dict() == {"key": "value"}
    assert not _list_temp_files(path)


@pytest.mark.skipif(IS_WINDOWS, reason="POSIX file modes")
def test_write_keeps_file_mode(tmp_path):
    path = str(tmp_path / "appstate.json")
    _write_state(path, {})
    os.chmod(path, 0o600)
    with app.State(path, lock=True) as state:
        state["key"] = "value"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_write_retries_while_windows_reader_holds_file(tmp_path, monkeypatch):
    path = str(tmp_path / "appstate.json")
    _write_state(path, {})
    real_replace = os.replace
    calls = []

    def _busy_replace(src, dst):
        calls.append(src)
        if len(calls) < 3:
            raise PermissionError(13, "Access is denied")
        return real_replace(src, dst)

    monkeypatch.setattr(app, "IS_WINDOWS", True)
    monkeypatch.setattr(os, "replace", _busy_replace)
    with app.State(path, lock=True) as state:
        state["key"] = "value"
    monkeypatch.undo()
    assert len(calls) == 3
    with app.State(path) as state:
        assert state.as_dict() == {"key": "value"}


def test_read_retries_while_windows_writer_replaces_file(tmp_path, monkeypatch):
    path = str(tmp_path / "appstate.json")
    _write_state(path, {"key": "value"})
    real_load_json = fs.load_json
    calls = []

    def _busy_load_json(file_path):
        calls.append(file_path)
        if len(calls) < 3:
            raise PermissionError(13, "Permission denied")
        return real_load_json(file_path)

    monkeypatch.setattr(app, "IS_WINDOWS", True)
    monkeypatch.setattr(fs, "load_json", _busy_load_json)
    with app.State(path) as state:
        assert state.as_dict() == {"key": "value"}
    assert len(calls) == 3
