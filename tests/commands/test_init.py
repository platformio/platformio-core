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

import copy
import os

import pytest

from platformio import fs
from platformio.package.manager.tool import ToolPackageManager
from platformio.project.commands.init import project_init_cmd
from platformio.project.config import ProjectConfig
from platformio.project.exception import ProjectEnvsNotAvailableError
from platformio.project.helpers import load_build_metadata
from platformio.project.integration import generator
from platformio.project.integration.generator import ProjectGenerator


def validate_pioproject(pioproject_dir):
    pioconf_path = os.path.join(pioproject_dir, "platformio.ini")
    assert os.path.isfile(pioconf_path) and os.path.getsize(pioconf_path) > 0
    assert os.path.isdir(os.path.join(pioproject_dir, "src")) and os.path.isdir(
        os.path.join(pioproject_dir, "lib")
    )


def test_init_default(clirunner, validate_cliresult, tmp_path):
    with fs.cd(str(tmp_path)):
        result = clirunner.invoke(project_init_cmd)
        validate_cliresult(result)
        validate_pioproject(str(tmp_path))


def test_init_duplicated_boards(clirunner, validate_cliresult, fake_registry, tmpdir):
    project_dir = str(tmpdir.join("ext_folder"))
    os.makedirs(project_dir)

    with fs.cd(os.path.dirname(project_dir)):
        result = clirunner.invoke(
            project_init_cmd,
            [
                "-d",
                os.path.basename(project_dir),
                "-b",
                "uno",
                "-b",
                "uno",
                "--no-install-dependencies",
            ],
        )
    validate_cliresult(result)
    validate_pioproject(project_dir)
    config = ProjectConfig(os.path.join(project_dir, "platformio.ini"))
    config.validate()
    assert set(config.sections()) == set(["env:uno"])


def test_init_ide_without_board(clirunner, tmpdir):
    with tmpdir.as_cwd():
        result = clirunner.invoke(project_init_cmd, ["--ide", "vscode"])
        assert result.exit_code != 0
        assert isinstance(result.exception, ProjectEnvsNotAvailableError)


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
def test_init_ide_picks_env(clirunner, validate_cliresult, tmpdir):
    def init(*args):
        result = clirunner.invoke(
            project_init_cmd, ["--ide", "vscode", "--no-install-dependencies", *args]
        )
        validate_cliresult(result)
        validate_pioproject(str(tmpdir))
        assert tmpdir.join(".vscode", "launch.json").check()
        return tmpdir.join(".vscode", "c_cpp_properties.json").read()

    with tmpdir.as_cwd():
        # the first board
        properties = init("-b", "host_one", "-b", "host_two")
        assert "BOARD_HOST_ONE" in properties
        assert "framework-host" in properties
        # by the environment name
        assert "BOARD_HOST_TWO" in init("-e", "host_two")
        # by the board
        assert "BOARD_HOST_TWO" in init("-b", "host_two")
        # back to the first one
        assert "BOARD_HOST_ONE" in init()


@pytest.fixture(name="native_metadata", scope="module")
def fixture_native_metadata(tmp_path_factory):
    project_dir = tmp_path_factory.mktemp("native")
    (project_dir / "platformio.ini").write_text("[env:native]\nplatform = native\n")
    return load_build_metadata(str(project_dir), "native")


@pytest.mark.registry
@pytest.mark.parametrize("ide", ProjectGenerator.get_supported_ides())
def test_init_ide_files(
    clirunner, validate_cliresult, tmp_path, monkeypatch, native_metadata, ide
):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    (tmp_path / "platformio.ini").write_text("[env:native]\nplatform = native\n")
    monkeypatch.setattr(
        generator, "load_build_metadata", lambda *_: copy.deepcopy(native_metadata)
    )
    before = set(tmp_path.rglob("*"))
    result = clirunner.invoke(
        project_init_cmd,
        ["-d", str(tmp_path), "--ide", ide, "--no-install-dependencies"],
    )
    validate_cliresult(result)
    created = {
        path.relative_to(tmp_path).as_posix()
        for path in set(tmp_path.rglob("*")) - before
    }
    expected = {
        "eclipse": {".cproject", ".project"},
        "vscode": {".vscode/c_cpp_properties.json", ".vscode/launch.json"},
    }
    assert created >= expected.get(ide, set())
    assert any((tmp_path / path).is_file() for path in created)


def test_init_special_board(clirunner, validate_cliresult, fake_registry, tmp_path):
    with fs.cd(str(tmp_path)):
        result = clirunner.invoke(project_init_cmd, ["-b", "uno"])
        validate_cliresult(result)
        validate_pioproject(str(tmp_path))
        config = ProjectConfig(str(tmp_path / "platformio.ini"))
        config.validate()
        assert config.items(env="uno", as_dict=True) == {
            "platform": "atmelavr",
            "board": "uno",
            "framework": ["arduino"],
        }
    # with the dependencies of the project
    assert [pkg.metadata.name for pkg in ToolPackageManager().get_installed()] == [
        "framework-arduino-avr",
        "tool-scons",
        "toolchain-atmelavr",
    ]


def test_init_enable_auto_uploading(
    clirunner, validate_cliresult, fake_registry, tmp_path
):
    with fs.cd(str(tmp_path)):
        result = clirunner.invoke(
            project_init_cmd,
            [
                "-b",
                "uno",
                "--project-option",
                "targets=upload",
                "--no-install-dependencies",
            ],
        )
        validate_cliresult(result)
        validate_pioproject(str(tmp_path))
        config = ProjectConfig(str(tmp_path / "platformio.ini"))
        config.validate()
        expected_result = dict(
            targets=["upload"], platform="atmelavr", board="uno", framework=["arduino"]
        )
        assert config.has_section("env:uno")
        assert sorted(config.items(env="uno", as_dict=True).items()) == sorted(
            expected_result.items()
        )


def test_init_custom_framework(clirunner, validate_cliresult, fake_registry, tmp_path):
    with fs.cd(str(tmp_path)):
        result = clirunner.invoke(
            project_init_cmd,
            [
                "-b",
                "teensy31",
                "--project-option",
                "framework=mbed",
                "--no-install-dependencies",
            ],
        )
        validate_cliresult(result)
        validate_pioproject(str(tmp_path))
        config = ProjectConfig(str(tmp_path / "platformio.ini"))
        config.validate()
        expected_result = dict(platform="teensy", board="teensy31", framework=["mbed"])
        assert config.has_section("env:teensy31")
        assert sorted(config.items(env="teensy31", as_dict=True).items()) == sorted(
            expected_result.items()
        )


def test_init_incorrect_board(clirunner, fake_registry):
    result = clirunner.invoke(project_init_cmd, ["-b", "missed_board"])
    assert result.exit_code == 2
    assert "Error: Invalid value for" in result.output
    assert isinstance(result.exception, SystemExit)
