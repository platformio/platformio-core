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

# Checks the core directory that the shared fixtures in tests/conftest.py
# give to tests, by running a nested pytest session with them as a plugin.

import os

pytest_plugins = ["pytester"]


def test_session_core_keeps_explicit_dir(pytester, monkeypatch, tmp_path):
    core_dir = str(tmp_path / "pio")
    monkeypatch.setenv("PLATFORMIO_CORE_DIR", core_dir)
    pytester.makepyfile(f"""
        import os

        def test_core_dir():
            assert os.environ["PLATFORMIO_CORE_DIR"] == {core_dir!r}
        """)
    result = pytester.runpytest("-p", "tests.conftest")
    result.assert_outcomes(passed=1)
    assert os.environ["PLATFORMIO_CORE_DIR"] == core_dir


def test_session_core_defaults_to_basetemp(pytester, monkeypatch):
    monkeypatch.delenv("PLATFORMIO_CORE_DIR", raising=False)
    pytester.makepyfile("""
        import os

        def test_core_dir(tmp_path_factory):
            basetemp = str(tmp_path_factory.getbasetemp())
            assert os.environ["PLATFORMIO_CORE_DIR"].startswith(basetemp)
        """)
    result = pytester.runpytest("-p", "tests.conftest")
    result.assert_outcomes(passed=1)
    assert "PLATFORMIO_CORE_DIR" not in os.environ
