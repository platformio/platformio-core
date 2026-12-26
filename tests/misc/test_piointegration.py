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

import glob
import importlib
import os
import sys
import types


def _load_piointegration(monkeypatch):
    scons_mod = types.ModuleType("SCons")
    defaults_mod = types.ModuleType("SCons.Defaults")
    subst_mod = types.ModuleType("SCons.Subst")
    script_mod = types.ModuleType("SCons.Script")
    script_mod.COMMAND_LINE_TARGETS = []
    scons_mod.Defaults = defaults_mod
    scons_mod.Subst = subst_mod
    scons_mod.Script = script_mod

    monkeypatch.setitem(sys.modules, "SCons", scons_mod)
    monkeypatch.setitem(sys.modules, "SCons.Defaults", defaults_mod)
    monkeypatch.setitem(sys.modules, "SCons.Subst", subst_mod)
    monkeypatch.setitem(sys.modules, "SCons.Script", script_mod)
    sys.modules.pop("platformio.builder.tools.piointegration", None)
    return importlib.import_module("platformio.builder.tools.piointegration")


def test_dump_integration_includes_sorts_toolchain_globs(monkeypatch, tmp_path):
    piointegration = _load_piointegration(monkeypatch)

    toolchain_path = tmp_path / "toolchain-atmelavr"
    gcc_dir = toolchain_path / "lib" / "gcc" / "avr" / "7.3.0"
    include_dir = gcc_dir / "include"
    include_fixed_dir = gcc_dir / "include-fixed"
    include_dir.mkdir(parents=True)
    include_fixed_dir.mkdir(parents=True)

    pkg = types.SimpleNamespace(
        path=str(toolchain_path),
        metadata=types.SimpleNamespace(name="toolchain-atmelavr"),
    )

    class _FakePlatform:
        def get_installed_packages(self, with_optional=False):
            assert with_optional is False
            return [pkg]

        def get_package_type(self, name):
            assert name == "toolchain-atmelavr"
            return "toolchain"

    class _FakeEnv:
        def get(self, key, default=None):
            return [] if key == "CPPPATH" else default

        def subst(self, value):
            return value

        def GetLibBuilders(self):  # pylint: disable=invalid-name
            return []

        def PioPlatform(self):  # pylint: disable=invalid-name
            return _FakePlatform()

    real_glob = glob.glob

    def _unsorted_glob(pattern):
        matches = real_glob(pattern)
        if str(include_dir) in matches and str(include_fixed_dir) in matches:
            return [str(include_fixed_dir), str(include_dir)]
        return matches

    monkeypatch.setattr(glob, "glob", _unsorted_glob)

    includes = piointegration.DumpIntegrationIncludes(_FakeEnv())
    assert includes["toolchain"] == [
        os.path.abspath(str(include_dir)),
        os.path.abspath(str(include_fixed_dir)),
    ]
