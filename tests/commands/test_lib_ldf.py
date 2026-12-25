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

# pylint: disable=redefined-outer-name

import importlib
from pathlib import Path

import pytest

from platformio import fs
from platformio.package.manager.core import get_core_package_dir

pytestmark = pytest.mark.registry


@pytest.fixture
def ldf_env(tmp_path, monkeypatch):
    # Only the small SCons package is needed: no platform, compiler, or build.
    scons_dir = Path(get_core_package_dir("tool-scons"))
    monkeypatch.syspath_prepend(str(next(scons_dir.glob("scons-local-*"))))
    script = importlib.import_module("SCons.Script")
    piolib = importlib.import_module("platformio.builder.tools.piolib")
    config_path = tmp_path / "platformio.ini"
    config_path.write_text("[env:portenta]\nlib_ldf_mode = deep+\n", encoding="utf8")
    (tmp_path / "src").mkdir()
    env = script.Environment(
        tools=["piobuild", "pioproject"],
        toolpath=[str(Path(fs.get_source_dir()) / "builder" / "tools")],
        BUILD_TYPE="release",
        PROJECT_CONFIG=str(config_path),
        PROJECT_DIR=str(tmp_path),
        PROJECT_SRC_DIR=str(tmp_path / "src"),
        PROJECT_INCLUDE_DIR=str(tmp_path / "include"),
        PROJECT_TEST_DIR=str(tmp_path / "test"),
        PIOENV="portenta",
        PIOPLATFORM="ststm32",
        PIOFRAMEWORK=["arduino"],
        CPPDEFINES=["ARDUINO_PORTENTA_H7_M7"],
        __PIO_LIB_BUILDERS=[],
    )
    piolib.generate(env)
    monkeypatch.setattr(piolib, "DefaultEnvironment", lambda: env)
    monkeypatch.setattr(piolib.LibBuilderBase, "_INCLUDE_DIRS_CACHE", None)
    return env, piolib


def add_library(ldf_env, path, name, architectures, headers):
    env, piolib = ldf_env
    path.mkdir(parents=True)
    (path / "library.properties").write_text(
        "name=%s\nversion=1.0.0\narchitectures=%s\n" % (name, architectures),
        encoding="utf8",
    )
    for filename, contents in headers.items():
        header = path / "src" / filename
        header.parent.mkdir(parents=True, exist_ok=True)
        header.write_text(contents, encoding="utf8")
    builder = piolib.LibBuilderFactory.new(env, str(path))
    if env.IsCompatibleLibBuilder(builder):
        env["__PIO_LIB_BUILDERS"].append(builder)
    return builder


@pytest.fixture
def wifi_libraries(ldf_env, tmp_path):
    nina = add_library(
        ldf_env,
        tmp_path / "libdeps" / "WiFiNINA",
        "WiFiNINA",
        "*",
        {
            "WiFi.h": '#include "WiFiUdp.h"\n',
            "WiFiNINA.h": '#include "WiFi.h"\n',
            "WiFiUdp.h": "",
            "WiFi.cpp": '#include "WiFi.h"\n',
        },
    )
    wifi = add_library(
        ldf_env,
        tmp_path / "framework" / "WiFi",
        "WiFi",
        "mbed_portenta",
        {
            "WiFi.h": '#include "WiFiUdp.h"\n',
            "WiFiUdp.h": "",
            "WiFi.cpp": '#include "WiFi.h"\n',
        },
    )
    return nina, wifi


@pytest.mark.parametrize("mode", ["chain", "chain+", "deep", "deep+"])
@pytest.mark.parametrize("compat_mode", ["soft", "strict"])
def test_portenta_wifi_header_prefers_compatible_library(
    ldf_env, wifi_libraries, tmp_path, mode, compat_mode
):
    env, piolib = ldf_env
    nina, wifi = wifi_libraries
    env.GetProjectConfig().set("env:portenta", "lib_ldf_mode", mode)
    if compat_mode == "strict":
        env.GetProjectConfig().set("env:portenta", "lib_compat_mode", compat_mode)
    connection = add_library(
        ldf_env,
        tmp_path / "libdeps" / "Arduino_ConnectionHandler",
        "Arduino_ConnectionHandler",
        "mbed_portenta,samd",
        {
            "Arduino_ConnectionHandler.h": "#ifdef ARDUINO_PORTENTA_H7_M7\n#include <WiFi.h>\n"
            "#include <WiFiUdp.h>\n#endif\n",
            "Arduino_ConnectionHandler.cpp": '#include "Arduino_ConnectionHandler.h"\n',
        },
    )
    cloud = add_library(
        ldf_env,
        tmp_path / "libdeps" / "ArduinoIoTCloud",
        "ArduinoIoTCloud",
        "mbed_portenta,samd,esp32",
        {
            "ArduinoIoTCloud.h": "#include <Arduino_ConnectionHandler.h>\n",
            "ArduinoIoTCloud.cpp": '#include "ArduinoIoTCloud.h"\n',
        },
    )
    (tmp_path / "src" / "main.cpp").write_text(
        "#include <ArduinoIoTCloud.h>\n",
        encoding="utf8",
    )
    # Both remain available: WiFiNINA declares architectures=*, as in the issue.
    assert env.GetProjectOption("lib_compat_mode") == compat_mode
    assert env.GetLibBuilders() == [nina, wifi, connection, cloud]
    project = piolib.ConfigureProjectLibBuilder(env)
    assert wifi.is_dependent
    assert not nina.is_dependent
    assert cloud in project.depbuilders
    assert connection.is_dependent


@pytest.mark.parametrize(
    "choice",
    ["off", "selected", "unique_header", "same_platform", "generic", "unspecified"],
)
def test_soft_compatibility_preserves_library_choices(
    ldf_env, wifi_libraries, tmp_path, choice
):
    # pylint: disable=protected-access
    env, piolib = ldf_env
    nina, wifi = wifi_libraries
    if choice == "off":
        env.GetProjectConfig().set("env:portenta", "lib_compat_mode", "off")
    elif choice == "unique_header":
        # Soft mode must still allow a uniquely named incompatible library.
        nina._manifest["platforms"] = ["atmelsam"]
    elif choice in ("same_platform", "generic", "unspecified"):
        # Libraries with equal compatibility keep their storage order.
        platforms = {"same_platform": ["ststm32"], "generic": ["*"], "unspecified": []}[
            choice
        ]
        nina._manifest["platforms"] = wifi._manifest["platforms"] = platforms
    header = "WiFiNINA.h" if choice == "unique_header" else "WiFi.h"
    (tmp_path / "src" / "main.cpp").write_text(
        "#include <%s>\n" % header, encoding="utf8"
    )
    project = piolib.ProjectAsLibBuilder(env, "$PROJECT_DIR", export_projenv=False)
    if choice == "selected":
        project.depend_on(nina, recursive=False)
    project.search_deps_recursive()
    assert nina.is_dependent
    assert not wifi.is_dependent
    assert project.depbuilders == [nina]


def test_selected_libraries_keep_relative_priority(ldf_env, wifi_libraries, tmp_path):
    env, piolib = ldf_env
    nina, wifi = wifi_libraries
    nina.is_dependent = wifi.is_dependent = True
    source = tmp_path / "src" / "main.cpp"
    source.write_text("#include <WiFi.h>\n", encoding="utf8")
    project = piolib.ProjectAsLibBuilder(env, "$PROJECT_DIR", export_projenv=False)
    includes = project.get_implicit_includes([str(source)])
    assert env.File(str(Path(nina.src_dir) / "WiFi.h")) in includes
    assert env.File(str(Path(wifi.src_dir) / "WiFi.h")) not in includes


def test_generic_library_precedes_incompatible_library(
    ldf_env, wifi_libraries, tmp_path
):
    env, piolib = ldf_env
    nina, wifi = wifi_libraries
    # pylint: disable=protected-access
    nina._manifest["platforms"] = ["atmelsam"]
    wifi._manifest["platforms"] = ["*"]
    (tmp_path / "src" / "main.cpp").write_text("#include <WiFi.h>\n", encoding="utf8")
    project = piolib.ConfigureProjectLibBuilder(env)
    assert project.depbuilders == [wifi]
    assert not nina.is_dependent
