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
from pathlib import Path

from SCons.Environment import Environment
from SCons.Script import DefaultEnvironment

from platformio.builder.tools import piobuild, piolib
from platformio.project.config import ProjectConfig


def _write_library(
    lib_root: Path,
    name: str,
    manifest: dict,
    headers: dict[str, str] | None = None,
    sources: dict[str, str] | None = None,
) -> Path:
    lib_dir = lib_root / name
    src_dir = lib_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (lib_dir / "library.json").write_text(json.dumps(manifest), encoding="utf8")
    for rel, content in (headers or {}).items():
        target = src_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf8")
    for rel, content in (sources or {}).items():
        target = src_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf8")
    return lib_dir


def _make_pio_env(
    project_dir: Path,
    lib_dirs: list[Path],
    platform_name: str = "espressif32",
    lib_compat_mode: str = "soft",
    lib_ldf_mode: str = "chain",
) -> Environment:
    framework_names = ["arduino"]
    ini_path = project_dir / "platformio.ini"
    ini_path.write_text(
        f"""[env:testenv]
platform = {platform_name}
framework = {', '.join(framework_names)}
lib_compat_mode = {lib_compat_mode}
lib_ldf_mode = {lib_ldf_mode}
""",
        encoding="utf8",
    )
    config = ProjectConfig(str(ini_path))

    env = DefaultEnvironment(tools=[])
    env.Replace(
        PROJECT_DIR=str(project_dir),
        PROJECT_SRC_DIR=str(project_dir / "src"),
        PROJECT_INCLUDE_DIR=str(project_dir / "include"),
        PROJECT_TEST_DIR=str(project_dir / "test"),
        PROJECT_LIBDEPS_DIR=str(project_dir / ".pio" / "libdeps"),
        PIOENV="testenv",
        PIOPLATFORM=platform_name,
        PIOFRAMEWORK=framework_names,
        BUILD_TYPE="release",
        LIBSOURCE_DIRS=[str(d) for d in lib_dirs],
        SRC_FILTER="",
        __PIO_LIB_BUILDERS=None,
    )

    def _get_project_config(_env):
        return config

    def _get_project_option(_env, name, default=None):
        return config.get("env:testenv", name, default)

    env.AddMethod(_get_project_config, "GetProjectConfig")
    env.AddMethod(_get_project_option, "GetProjectOption")
    env.AddMethod(lambda _e, *_a, **_kw: None, "ProcessFlags")
    env.AddMethod(lambda _e, *_a, **_kw: None, "ProcessUnFlags")
    env.AddMethod(lambda _e: None, "ConfigureTestTarget")
    env.AddMethod(lambda _e: None, "ProcessCompileDbToolchainOption")
    env.AddMethod(piobuild.MatchSourceFiles, "MatchSourceFiles")
    piolib.generate(env)
    piolib.LibBuilderBase._INCLUDE_DIRS_CACHE = None  # pylint: disable=protected-access
    return env


def _setup_project_dirs(tmp_path: Path) -> tuple[Path, Path]:
    project_dir = tmp_path / "project"
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "include").mkdir(parents=True, exist_ok=True)
    lib_dir = project_dir / "lib"
    lib_dir.mkdir(parents=True, exist_ok=True)
    return project_dir, lib_dir


def test_strict_lib_compat_mode_propagates_to_transitive_manifest_deps(tmp_path):
    project_dir, lib_dir = _setup_project_dirs(tmp_path)
    _write_library(
        lib_dir,
        "esp32-common-lib",
        {
            "name": "esp32-common-lib",
            "version": "1.0.0",
            "platforms": ["espressif32"],
            "frameworks": ["arduino"],
            "dependencies": [{"name": "ESPAsyncWebServer", "version": "^3.7.7"}],
            "build": {"libCompatMode": "strict"},
        },
        headers={"esp32_common.h": "#pragma once\n"},
    )
    _write_library(
        lib_dir,
        "ESPAsyncWebServer",
        {
            "name": "ESPAsyncWebServer",
            "version": "3.7.7",
            "frameworks": ["arduino"],
            "dependencies": [{"name": "RPAsyncTCP", "version": "^1.3.2"}],
        },
        headers={"ESPAsyncWebServer.h": "#pragma once\n"},
    )
    _write_library(
        lib_dir,
        "RPAsyncTCP",
        {
            "name": "RPAsyncTCP",
            "version": "1.3.2",
            "platforms": ["raspberrypi"],
            "frameworks": ["arduino"],
        },
        headers={"RPAsyncTCP.h": "#pragma once\n"},
    )

    env = _make_pio_env(project_dir, [lib_dir], platform_name="espressif32")
    builders = {lb.name: lb for lb in env.GetLibBuilders()}

    common_lb = builders["esp32-common-lib"]
    async_ws_lb = builders["ESPAsyncWebServer"]
    rp_tcp_lb = builders["RPAsyncTCP"]

    common_lb.search_deps_recursive()

    assert async_ws_lb in common_lb.depbuilders
    assert async_ws_lb.effective_lib_compat_mode == "strict"
    assert rp_tcp_lb not in async_ws_lb.depbuilders
    assert not rp_tcp_lb.is_dependent


def test_dependency_manifest_platform_filter_excludes_other_platforms(tmp_path):
    project_dir, lib_dir = _setup_project_dirs(tmp_path)
    _write_library(
        lib_dir,
        "ESPAsyncWebServer",
        {
            "name": "ESPAsyncWebServer",
            "version": "3.7.7",
            "frameworks": ["arduino"],
            "dependencies": [
                {
                    "name": "RPAsyncTCP",
                    "version": "^1.3.2",
                    "platforms": "raspberrypi",
                }
            ],
        },
    )
    # Intentionally omit top-level "platforms" on RPAsyncTCP itself
    _write_library(
        lib_dir,
        "RPAsyncTCP",
        {"name": "RPAsyncTCP", "version": "1.3.2", "frameworks": ["arduino"]},
    )

    env_esp = _make_pio_env(project_dir, [lib_dir], platform_name="espressif32")
    builders_esp = {lb.name: lb for lb in env_esp.GetLibBuilders()}
    builders_esp["ESPAsyncWebServer"].search_deps_recursive()
    assert (
        builders_esp["RPAsyncTCP"] not in builders_esp["ESPAsyncWebServer"].depbuilders
    )

    env_rpi = _make_pio_env(project_dir, [lib_dir], platform_name="raspberrypi")
    builders_rpi = {lb.name: lb for lb in env_rpi.GetLibBuilders()}
    builders_rpi["ESPAsyncWebServer"].search_deps_recursive()
    assert builders_rpi["RPAsyncTCP"] in builders_rpi["ESPAsyncWebServer"].depbuilders


def test_strict_lib_compat_mode_filters_include_discovered_deps(tmp_path):
    project_dir, lib_dir = _setup_project_dirs(tmp_path)
    _write_library(
        lib_dir,
        "esp32-common-lib",
        {
            "name": "esp32-common-lib",
            "version": "1.0.0",
            "platforms": ["espressif32"],
            "frameworks": ["arduino"],
            "build": {"libCompatMode": "strict"},
        },
        headers={"esp32_common.h": '#include "ESPAsyncWebServer.h"\n'},
    )
    _write_library(
        lib_dir,
        "ESPAsyncWebServer",
        {"name": "ESPAsyncWebServer", "version": "3.7.7", "frameworks": ["arduino"]},
        headers={"ESPAsyncWebServer.h": '#include "RPAsyncTCP.h"\n'},
    )
    _write_library(
        lib_dir,
        "RPAsyncTCP",
        {
            "name": "RPAsyncTCP",
            "version": "1.3.2",
            "platforms": ["raspberrypi"],
            "frameworks": ["arduino"],
        },
        headers={"RPAsyncTCP.h": "#pragma once\n"},
    )

    env = _make_pio_env(project_dir, [lib_dir], platform_name="espressif32")
    builders = {lb.name: lb for lb in env.GetLibBuilders()}
    common_lb = builders["esp32-common-lib"]
    async_ws_lb = builders["ESPAsyncWebServer"]
    rp_tcp_lb = builders["RPAsyncTCP"]

    common_lb.search_deps_recursive(
        [str(lib_dir / "esp32-common-lib" / "src" / "esp32_common.h")]
    )

    assert async_ws_lb in common_lb.depbuilders
    assert rp_tcp_lb not in async_ws_lb.depbuilders
    assert not rp_tcp_lb.is_dependent


def test_strict_compat_prunes_previsited_dependency_subtrees(tmp_path):
    project_dir, lib_dir = _setup_project_dirs(tmp_path)
    _write_library(
        lib_dir,
        "esp32-common-lib",
        {
            "name": "esp32-common-lib",
            "version": "1.0.0",
            "platforms": ["espressif32"],
            "frameworks": ["arduino"],
            "dependencies": [{"name": "ESPAsyncWebServer"}],
            "build": {"libCompatMode": "strict"},
        },
    )
    _write_library(
        lib_dir,
        "ESPAsyncWebServer",
        {
            "name": "ESPAsyncWebServer",
            "version": "3.7.7",
            "frameworks": ["arduino"],
            "dependencies": [{"name": "RPAsyncTCP"}],
        },
    )
    _write_library(
        lib_dir,
        "RPAsyncTCP",
        {
            "name": "RPAsyncTCP",
            "version": "1.3.2",
            "platforms": ["raspberrypi"],
            "frameworks": ["arduino"],
        },
    )

    env = _make_pio_env(project_dir, [lib_dir], platform_name="espressif32")
    builders = {lb.name: lb for lb in env.GetLibBuilders()}
    common_lb = builders["esp32-common-lib"]
    async_ws_lb = builders["ESPAsyncWebServer"]
    rp_tcp_lb = builders["RPAsyncTCP"]

    # Simulate non-strict library being processed before strict parent
    async_ws_lb.search_deps_recursive()
    assert rp_tcp_lb in async_ws_lb.depbuilders

    common_lb.search_deps_recursive()
    assert async_ws_lb in common_lb.depbuilders
    assert rp_tcp_lb not in async_ws_lb.depbuilders


def test_compat_mode_off_keeps_platform_scoped_dependency(tmp_path):
    project_dir, lib_dir = _setup_project_dirs(tmp_path)
    _write_library(
        lib_dir,
        "ESPAsyncWebServer",
        {
            "name": "ESPAsyncWebServer",
            "version": "3.7.7",
            "dependencies": [{"name": "RPAsyncTCP", "platforms": ["raspberrypi"]}],
        },
    )
    _write_library(
        lib_dir,
        "RPAsyncTCP",
        {"name": "RPAsyncTCP", "version": "1.3.2", "platforms": ["raspberrypi"]},
    )

    env = _make_pio_env(
        project_dir, [lib_dir], platform_name="espressif32", lib_compat_mode="off"
    )
    builders = {lb.name: lb for lb in env.GetLibBuilders()}
    builders["ESPAsyncWebServer"].search_deps_recursive()
    assert builders["RPAsyncTCP"] in builders["ESPAsyncWebServer"].depbuilders


def test_configure_project_lib_builder_with_strict_lib(tmp_path):
    project_dir, lib_dir = _setup_project_dirs(tmp_path)
    (project_dir / "src" / "main.cpp").write_text(
        '#include "esp32_common.h"\nint main() { return 0; }\n', encoding="utf8"
    )
    _write_library(
        lib_dir,
        "esp32-common-lib",
        {
            "name": "esp32-common-lib",
            "version": "1.0.0",
            "platforms": ["espressif32"],
            "frameworks": ["arduino"],
            "dependencies": [{"name": "ESPAsyncWebServer"}],
            "build": {"libCompatMode": "strict"},
        },
        headers={"esp32_common.h": "#pragma once\n"},
    )
    _write_library(
        lib_dir,
        "ESPAsyncWebServer",
        {
            "name": "ESPAsyncWebServer",
            "version": "3.7.7",
            "frameworks": ["arduino"],
            "dependencies": [{"name": "RPAsyncTCP"}],
        },
        headers={"ESPAsyncWebServer.h": '#include "RPAsyncTCP.h"\n'},
    )
    _write_library(
        lib_dir,
        "RPAsyncTCP",
        {
            "name": "RPAsyncTCP",
            "version": "1.3.2",
            "platforms": ["raspberrypi"],
            "frameworks": ["arduino"],
        },
        headers={"RPAsyncTCP.h": "#pragma once\n"},
    )

    env = _make_pio_env(
        project_dir,
        [lib_dir],
        platform_name="espressif32",
        lib_compat_mode="soft",
        lib_ldf_mode="chain+",
    )
    project = env.ConfigureProjectLibBuilder()
    builders = {lb.name: lb for lb in env.GetLibBuilders()}

    assert builders["esp32-common-lib"] in project.depbuilders
    assert builders["ESPAsyncWebServer"] in builders["esp32-common-lib"].depbuilders
    assert builders["RPAsyncTCP"] not in builders["ESPAsyncWebServer"].depbuilders
    assert not builders["RPAsyncTCP"].is_dependent
