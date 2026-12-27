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

import hashlib
import json
import os

from platformio.commands.lib import cli as cmd_lib
from platformio.package.commands.install import package_install_cmd
from platformio.package.exception import UnknownPackageError
from platformio.project.config import ProjectConfig
from platformio.util import strip_ansi_codes

NO_MANIFEST_URL = "https://example.com/no-manifest.tar.gz"


def md5(text):
    return hashlib.md5(text.encode()).hexdigest()


def test_saving_deps(clirunner, validate_cliresult, fake_registry, tmpdir_factory):
    project_dir = tmpdir_factory.mktemp("project")
    project_dir.join("platformio.ini").write("""
[env]
lib_deps = ArduinoJson

[env:one]
board = devkit

[env:two]
framework = foo
lib_deps =
    CustomLib
    ArduinoJson @ 6.18.5
""")
    result = clirunner.invoke(
        cmd_lib,
        ["-d", str(project_dir), "install", "64", "knolleary/PubSubClient@~2.7"],
    )
    validate_cliresult(result)
    aj_version = fake_registry.latest("library", "bblanchon/ArduinoJson")
    config = ProjectConfig(os.path.join(str(project_dir), "platformio.ini"))
    assert sorted(config.get("env:one", "lib_deps")) == sorted(
        [
            "bblanchon/ArduinoJson@^%s" % aj_version,
            "knolleary/PubSubClient@~2.7",
        ]
    )
    assert sorted(config.get("env:two", "lib_deps")) == sorted(
        [
            "CustomLib",
            "bblanchon/ArduinoJson@^%s" % aj_version,
            "knolleary/PubSubClient@~2.7",
        ]
    )

    # ensure "build" version without NPM spec
    result = clirunner.invoke(
        cmd_lib,
        ["-d", str(project_dir), "-e", "one", "install", "mbed-sam-grove/LinkedList"],
    )
    validate_cliresult(result)
    ll_version = fake_registry.latest("library", "mbed-sam-grove/LinkedList")
    config = ProjectConfig(os.path.join(str(project_dir), "platformio.ini"))
    assert sorted(config.get("env:one", "lib_deps")) == sorted(
        [
            "bblanchon/ArduinoJson@^%s" % aj_version,
            "knolleary/PubSubClient@~2.7",
            "mbed-sam-grove/LinkedList@%s" % ll_version,
        ]
    )

    # check external package via Git repo
    result = clirunner.invoke(
        cmd_lib,
        [
            "-d",
            str(project_dir),
            "-e",
            "one",
            "install",
            "https://github.com/gioblu/PJON.git#3.0 @ 3.0.0",
        ],
    )
    validate_cliresult(result)
    config = ProjectConfig(os.path.join(str(project_dir), "platformio.ini"))
    assert len(config.get("env:one", "lib_deps")) == 4
    assert config.get("env:one", "lib_deps")[3] == (
        "https://github.com/gioblu/PJON.git#3.0 @ 3.0.0"
    )

    # test uninstalling
    # from all envs
    result = clirunner.invoke(
        cmd_lib, ["-d", str(project_dir), "uninstall", "ArduinoJson"]
    )
    validate_cliresult(result)
    # from "one" env
    result = clirunner.invoke(
        cmd_lib,
        [
            "-d",
            str(project_dir),
            "-e",
            "one",
            "uninstall",
            "knolleary/PubSubClient@~2.7",
        ],
    )
    validate_cliresult(result)
    config = ProjectConfig(os.path.join(str(project_dir), "platformio.ini"))
    assert len(config.get("env:one", "lib_deps")) == 2
    assert len(config.get("env:two", "lib_deps")) == 2
    assert config.get("env:one", "lib_deps") == [
        "mbed-sam-grove/LinkedList@%s" % ll_version,
        "https://github.com/gioblu/PJON.git#3.0 @ 3.0.0",
    ]
    assert config.get("env:two", "lib_deps") == [
        "CustomLib",
        "knolleary/PubSubClient@~2.7",
    ]

    # test list
    result = clirunner.invoke(cmd_lib, ["-d", str(project_dir), "list"])
    validate_cliresult(result)
    revision = fake_registry.revisions["gioblu/PJON"]["3.0"]
    assert "PJON @ 3.0.0+sha.%s" % revision in result.stdout
    result = clirunner.invoke(
        cmd_lib, ["-d", str(project_dir), "list", "--json-output"]
    )
    validate_cliresult(result)
    data = {}
    for key, value in json.loads(result.stdout).items():
        data[os.path.basename(key)] = value
    assert len(data["two"]) == 1
    assert data["two"][0]["name"] == "PubSubClient"
    assert "__pkg_dir" in data["one"][0]
    pjon = next(item for item in data["one"] if item["name"] == "PJON")
    assert pjon["__src_url"] == "git+https://github.com/gioblu/PJON.git#3.0"
    assert pjon["version"] == "3.0.0+sha.%s" % revision


def installed_dirs(core_dir):
    return set(os.listdir(os.path.join(core_dir, "lib")))


def installed_versions(clirunner, validate_cliresult):
    result = clirunner.invoke(cmd_lib, ["-g", "list", "--json-output"])
    validate_cliresult(result)
    return {
        "{name}@{version}".format(**item): item for item in json.loads(result.stdout)
    }


def test_global_install(clirunner, validate_cliresult, fake_registry):
    core_dir = os.environ["PLATFORMIO_CORE_DIR"]
    revisions = fake_registry.revisions["gioblu/PJON"]
    archive_url = "https://github.com/bblanchon/ArduinoJson/archive/v5.8.2.zip"
    result = clirunner.invoke(
        cmd_lib,
        ["-g", "install"]
        # registry: by ID, name, requirements, a name with a space
        + ["64", "ArduinoJson@~6", "Adafruit PN532@1.3.2", "AsyncMqttClient@<=0.8.2"]
        # archive: plain, with requirements, with a custom name
        + [archive_url, archive_url + "@5.8.2", "Custom=" + NO_MANIFEST_URL]
        # repository: two tags of the same one
        + ["https://github.com/gioblu/PJON.git#3.0"]
        + ["https://github.com/gioblu/PJON.git#6.2"],
    )
    validate_cliresult(result)
    # versions of the same package live side by side, dependencies are installed
    arduino_json_src = "ArduinoJson@src-%s" % md5(archive_url)
    assert installed_dirs(core_dir) == {
        "ArduinoJson",
        "ArduinoJson@6.21.6",
        arduino_json_src,
        "Adafruit PN532",
        "Adafruit BusIO",
        "AsyncMqttClient",
        "AsyncTCP",
        "ESPAsyncTCP",
        "Custom",
        "PJON",
        "PJON@src-%s" % md5("git+https://github.com/gioblu/PJON.git#3.0"),
    }
    items = installed_versions(clirunner, validate_cliresult)
    assert set(items) >= {
        "ArduinoJson@5.8.2",
        "ArduinoJson@6.21.6",
        "ArduinoJson@%s" % fake_registry.latest("library", "bblanchon/ArduinoJson"),
        "PJON@3.0.0+sha.%s" % revisions["3.0"],
        "PJON@6.2.0+sha.%s" % revisions["6.2"],
    }
    pjon = items["PJON@6.2.0+sha.%s" % revisions["6.2"]]
    assert pjon["__src_url"] == "git+https://github.com/gioblu/PJON.git#6.2"
    result = clirunner.invoke(cmd_lib, ["-g", "list"])
    validate_cliresult(result)
    assert "required: git+https://github.com/gioblu/PJON.git#3.0" in result.output
    assert "required: %s" % archive_url in result.output

    # nothing is downloaded or cloned twice
    fake_registry.requests.clear()
    for spec in (NO_MANIFEST_URL, "https://github.com/gioblu/PJON.git#6.2"):
        spec = "Custom=" + spec if spec == NO_MANIFEST_URL else spec
        result = clirunner.invoke(cmd_lib, ["-g", "install", spec])
        validate_cliresult(result)
        assert "is already installed" in result.output
    assert not fake_registry.requests

    # the archive does not meet the requirements
    result = clirunner.invoke(cmd_lib, ["-g", "install", archive_url + "@1.2.3"])
    assert result.exit_code != 0

    # unknown library
    result = clirunner.invoke(cmd_lib, ["-g", "install", "Unknown"])
    assert isinstance(result.exception, UnknownPackageError)

    # uninstall by the package directory, name, URL and requirements
    result = clirunner.invoke(cmd_lib, ["-g", "uninstall", pjon["__pkg_dir"]])
    validate_cliresult(result)
    assert "Removing PJON @ 6.2.0" in strip_ansi_codes(result.output)
    result = clirunner.invoke(
        cmd_lib,
        ["-g", "uninstall", "Adafruit PN532", archive_url, "ArduinoJson@!=7.4.3"],
    )
    validate_cliresult(result)
    # the other version of PJON takes the free place
    assert installed_dirs(core_dir) == {
        "ArduinoJson",
        "AsyncMqttClient",
        "AsyncTCP",
        "ESPAsyncTCP",
        "Custom",
        "PJON",
    }
    result = clirunner.invoke(cmd_lib, ["-g", "uninstall", "Unknown"])
    assert isinstance(result.exception, UnknownPackageError)


def test_update(clirunner, validate_cliresult, fake_registry, tmpdir_factory):
    storage_dir = str(tmpdir_factory.mktemp("test-updates"))

    def outdated(*args):
        result = clirunner.invoke(
            cmd_lib, ["-d", storage_dir, "update", "--dry-run", "--json-output", *args]
        )
        validate_cliresult(result)
        return json.loads(result.stdout)

    result = clirunner.invoke(
        cmd_lib,
        ["-d", storage_dir, "install", "ArduinoJson @ 6.18.5", "Nanopb @ 0.4.8"],
    )
    validate_cliresult(result)
    assert [
        (item["name"], item["version"], item["versionWanted"], item["versionLatest"])
        for item in outdated()
    ] == [
        ("ArduinoJson", "6.18.5", None, "7.4.3"),
        ("Nanopb", "0.4.8", None, "0.4.91"),
    ]

    # check with spec
    items = outdated("ArduinoJson @ ^6")
    assert len(items) == 1
    assert items[0]["versionWanted"] == "6.21.6"
    assert items[0]["versionLatest"] == "7.4.3"

    # update with spec
    result = clirunner.invoke(
        cmd_lib, ["-d", storage_dir, "update", "--silent", "ArduinoJson @ ^6.18.5"]
    )
    validate_cliresult(result)
    result = clirunner.invoke(cmd_lib, ["-d", storage_dir, "list", "--json-output"])
    validate_cliresult(result)
    assert [item["version"] for item in json.loads(result.stdout)] == [
        "6.21.6",
        "0.4.8",
    ]
    result = clirunner.invoke(
        cmd_lib, ["-d", storage_dir, "update", "ArduinoJson @ ^6"]
    )
    validate_cliresult(result)
    assert "ArduinoJson@6.21.6 is already up-to-date" in result.stdout

    # update by the package directory
    result = clirunner.invoke(
        cmd_lib, ["-d", storage_dir, "update", outdated("Nanopb")[0]["__pkg_dir"]]
    )
    validate_cliresult(result)
    assert "Removing Nanopb @ 0.4.8" in strip_ansi_codes(result.output)
    assert not outdated("Nanopb")

    # unknown library
    result = clirunner.invoke(cmd_lib, ["-d", storage_dir, "update", "Unknown"])
    assert isinstance(result.exception, UnknownPackageError)

    # "--dry-run" works only with JSON
    result = clirunner.invoke(cmd_lib, ["-d", storage_dir, "update", "--dry-run"])
    assert "This command is deprecated" in str(result.exception)


def test_registry_commands(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(cmd_lib, ["search", "OneWire"])
    validate_cliresult(result)
    assert "Found 2 packages" in result.output
    # filters become search qualifiers; "AsyncTCP" is for espressif32 only
    result = clirunner.invoke(cmd_lib, ["search", "AsyncTCP", "--platform=espressif32"])
    validate_cliresult(result)
    assert "Found 1 packages" in result.output
    result = clirunner.invoke(cmd_lib, ["search", "OneWire", "--json-output"])
    validate_cliresult(result)
    assert json.loads(result.output)["total"] == 2

    result = clirunner.invoke(cmd_lib, ["show", "64"])
    validate_cliresult(result)
    assert "bblanchon/ArduinoJson" in result.output
    result = clirunner.invoke(cmd_lib, ["show", "ArduinoJson", "--json-output"])
    validate_cliresult(result)
    assert json.loads(result.output)["id"] == 64

    result = clirunner.invoke(cmd_lib, ["stats", "--json-output"])
    validate_cliresult(result)
    assert "updated" in json.loads(result.output)


def test_builtin(clirunner, validate_cliresult, fake_registry, tmp_path):
    # libraries that come with a dev-platform's framework package
    framework_dir = tmp_path / "framework-builtin"
    library_dir = framework_dir / "libraries" / "Builtin"
    library_dir.mkdir(parents=True)
    (framework_dir / "package.json").write_text(
        '{"name": "framework-builtin", "version": "1.0.0"}'
    )
    (library_dir / "library.json").write_text('{"name": "Builtin", "version": "1.0.0"}')
    platform_dir = tmp_path / "platform"
    platform_dir.mkdir()
    (platform_dir / "platform.json").write_text("""
{
    "name": "builtin",
    "title": "Builtin",
    "version": "1.0.0",
    "description": "Platform with built-in libraries",
    "engines": {"platformio": "^6"},
    "frameworks": {"arduino": {"package": "framework-builtin"}},
    "packages": {"framework-builtin": {"type": "framework", "version": "*"}}
}
""")
    for option, package_dir in (("-t", framework_dir), ("-p", platform_dir)):
        result = clirunner.invoke(
            package_install_cmd, ["-g", option, "file://%s" % package_dir]
        )
        validate_cliresult(result)
    result = clirunner.invoke(cmd_lib, ["builtin"])
    validate_cliresult(result)
    assert "Builtin" in result.output
    result = clirunner.invoke(cmd_lib, ["builtin", "--json-output"])
    validate_cliresult(result)
    storages = json.loads(result.output)
    assert [item["name"] for item in storages[0]["items"]] == ["Builtin"]
