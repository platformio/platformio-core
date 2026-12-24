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

"""What the fake registry serves: tiny packages with real names and versions.

They hold manifests and dependencies, not sources or binaries.
"""

import json

from platformio.dependencies import get_core_dependencies
from platformio.util import get_systype
from tests.fake_registry import make_tarball, make_zip

SCONS_VERSION = get_core_dependencies()["tool-scons"].lstrip("~")

# picks the framework package by the board's core, like the real atmelavr
ATMELAVR_PLATFORM_PY = """
from platformio.public import PlatformBase

class AtmelavrPlatform(PlatformBase):
    def configure_default_packages(self, variables, targets):
        if "arduino" in variables.get("pioframework", []):
            board = self.board_config(variables.get("board"))
            if board.get("build.core") == "tiny":
                self.frameworks["arduino"]["package"] = "framework-arduino-avr-attiny"
        return super().configure_default_packages(variables, targets)
"""

# has no board of the other platforms
SIFIVE_PLATFORM_PY = """
from platformio.public import PlatformBase

class SifivePlatform(PlatformBase):
    def configure_default_packages(self, variables, targets):
        self.board_config(variables.get("board"))
        return super().configure_default_packages(variables, targets)
"""

OPENOCD_PY = """
import sys

if sys.argv[1:] != ["--version"]:
    sys.exit("openocd: unrecognized option")
print("Open On-Chip Debugger")
"""


def board(name, mcu, frameworks, core="arduino"):
    return {
        "name": name,
        "vendor": "Vendor",
        "url": "https://example.com",
        "frameworks": frameworks,
        "build": {"mcu": mcu, "f_cpu": "16000000L", "core": core},
        "upload": {"maximum_ram_size": 2048, "maximum_size": 32256},
    }


def platform_manifest(name, version, frameworks=None, packages=None):
    return {
        "name": name,
        "title": name.capitalize(),
        "version": version,
        "description": "%s platform" % name,
        "engines": {"platformio": "^6"},
        "frameworks": frameworks or {},
        "packages": packages or {},
    }


def add_atmelavr(registry, version, toolchain, attiny):
    packages = {
        "toolchain-atmelavr": {"type": "toolchain", "version": toolchain},
        "framework-arduino-avr": {
            "type": "framework",
            "optional": True,
            "version": "~5.4.0",
        },
        "framework-arduino-avr-attiny": {
            "type": "framework",
            "optional": True,
            "version": attiny,
        },
        "tool-avrdude": {
            "type": "uploader",
            "optional": True,
            "version": "~1.60300.0",
        },
    }
    for options in packages.values():
        options["owner"] = "platformio"
    registry.add_platform(
        platform_manifest(
            "atmelavr",
            version,
            frameworks={"arduino": {"package": "framework-arduino-avr"}},
            packages=packages,
        ),
        boards={
            "uno": board("Arduino Uno", "atmega328p", ["arduino"]),
            "attiny88": board("Generic ATtiny88", "attiny88", ["arduino"], "tiny"),
        },
        files={"platform.py": ATMELAVR_PLATFORM_PY},
    )


def add_platforms(registry):
    add_atmelavr(registry, "2.2.0", "~1.50400.0", "~1.3.0")
    add_atmelavr(registry, "3.4.0", "~1.70300.0", "~1.5.0")
    add_atmelavr(registry, "4.2.0", "~1.70300.0", "~1.5.0")
    add_atmelavr(registry, "5.1.0", "~1.70300.0", "~1.5.0")
    registry.add_platform(
        platform_manifest("teensy", "5.0.0", {"arduino": {}, "mbed": {}}),
        boards={
            "teensy31": board("Teensy 3.1", "mk20dx256", ["arduino", "mbed"]),
        },
    )
    registry.add_platform(
        platform_manifest("sifive", "5.0.0"), files={"platform.py": SIFIVE_PLATFORM_PY}
    )
    registry.add_platform(platform_manifest("native", "1.2.1"))


def add_tools(registry):
    for name, versions in {
        "tool-scons": [SCONS_VERSION],
        "tool-avrdude": ["1.60300.200527"],
        "toolchain-atmelavr": ["1.50400.190710", "1.70300.191015"],
        "framework-arduino-avr": ["5.4.0"],
        "framework-arduino-avr-attiny": ["1.3.2", "1.4.1", "1.5.2"],
    }.items():
        for version in versions:
            registry.add_tool(name, version)
    for version in ("1.20310.0", "2.41100.0"):
        registry.add_tool("tool-esptoolpy", version, system="*")
    registry.add_tool(
        "tool-openocd",
        "2.1100.211028",
        {"bin/openocd.py": OPENOCD_PY},
        system=[get_systype()],
    )
    registry.add_tool("tool-other-system", "1.0.0", system=["unknown_system"])


def add_libraries(registry):
    one_wire = {"paulstoffregen/OneWire": "^2.3.5"}
    for spec, versions, dependencies, fields in [
        ("paulstoffregen/OneWire", ["2.3.5", "2.3.8"], None, {"id": 1}),
        ("someone/OneWire", ["1.0.0"], None, {}),
        (
            "bblanchon/ArduinoJson",
            ["5.13.4", "6.18.5", "6.19.4", "6.21.6", "7.4.3"],
            None,
            {"id": 64},
        ),
        (
            "milesburton/DallasTemperature",
            ["3.9.0", "3.9.1", "3.11.0", "4.0.5"],
            one_wire,
            {},
        ),
        ("knolleary/PubSubClient", ["2.7", "2.8"], None, {}),
        ("nanopb/Nanopb", ["0.4.8", "0.4.91"], None, {}),
        ("mbed-sam-grove/LinkedList", ["0.0.0+sha.d8a5d3b"], None, {}),
        ("adafruit/Adafruit BusIO", ["1.17.0"], None, {}),
        (
            "adafruit/Adafruit PN532",
            ["1.3.2", "1.3.4"],
            {"adafruit/Adafruit BusIO": "*"},
            {},
        ),
        ("me-no-dev/AsyncTCP", ["1.1.1"], None, {"platforms": ["espressif32"]}),
        ("me-no-dev/ESPAsyncTCP", ["1.2.2"], None, {"platforms": ["espressif8266"]}),
        (
            "marvinroger/AsyncMqttClient",
            ["0.8.2", "0.9.0"],
            [
                {"name": "ESPAsyncTCP", "platforms": "espressif8266"},
                {"name": "AsyncTCP", "platforms": "espressif32"},
            ],
            {},
        ),
        ("thomasfredericks/Bounce2", ["2.72.0"], None, {}),
        (
            "marvinroger/Homie",
            ["3.0.1"],
            {
                "bblanchon/ArduinoJson": "^6",
                "marvinroger/AsyncMqttClient": "^0.9.0",
                "thomasfredericks/Bounce2": "^2.1.0",
            },
            {},
        ),
    ]:
        for version in versions:
            registry.add_library(spec, version, dependencies, **fields)


def add_external_libraries(registry):
    def library(name, version):
        return {"library.json": json.dumps({"name": name, "version": version})}

    registry.add_file(
        "https://github.com/esphome/ESPAsyncWebServer/archive/refs/tags/v2.1.0.zip",
        make_zip(
            {
                "ESPAsyncWebServer-2.1.0/" + path: text
                for path, text in library("ESPAsyncWebServer-esphome", "2.1.0").items()
            }
        ),
    )
    registry.add_file(
        "https://github.com/bblanchon/ArduinoJson/archive/v5.8.2.zip",
        make_zip(library("ArduinoJson", "5.8.2")),
    )
    # no manifest: Core makes one, named after the archive or the custom name
    registry.add_file(
        "https://example.com/no-manifest.tar.gz",
        make_tarball({"docs/a.txt": "", "answer.cpp": "int answer = 42;\n"}),
    )


def add_remote_files(registry):
    """Files that Core reads from other sites."""
    registry.add_file(
        "https://raw.githubusercontent.com/spdx/license-list-data/v3.29.0"
        "/json/licenses.json",
        json.dumps(
            {
                "licenses": [
                    {"licenseId": id_}
                    for id_ in (
                        "Apache-2.0",
                        "BSD-3-Clause",
                        "LGPL-2.1-or-later",
                        "MIT",
                    )
                ]
            }
        ).encode(),
    )
    registry.add_file(
        "https://pypi.org/pypi/platformio/json",
        json.dumps({"info": {"version": "98.0.0"}}).encode(),
    )
    registry.add_file(
        "https://raw.githubusercontent.com/platformio/platformio-core/develop"
        "/platformio/__init__.py",
        b'VERSION = (99, 0, "0a1")\n',
    )


def add_git_repos(registry):
    """Returns {repository: {tag: short revision}}."""

    def library(name, version, dependencies=None):
        manifest = {"name": name, "version": version}
        if dependencies:
            manifest["dependencies"] = dependencies
        return {"library.json": json.dumps(manifest)}

    return {
        path: registry.add_git_repo(path, revisions)
        for path, revisions in {
            "milesburton/Arduino-Temperature-Control-Library": [
                (
                    "3.9.0",
                    library(
                        "DallasTemperature",
                        "3.9.0",
                        {"paulstoffregen/OneWire": "^2.3.5"},
                    ),
                )
            ],
            "bblanchon/ArduinoJson": [("v6.19.0", library("ArduinoJson", "6.19.0"))],
            "gioblu/PJON": [
                ("3.0", library("PJON", "3.0.0")),
                ("6.2", library("PJON", "6.2.0")),
            ],
            "platformio/platform-espressif8266": [
                (
                    "v4.2.1",
                    {
                        "platform.json": json.dumps(
                            platform_manifest("espressif8266", "4.2.1")
                        )
                    },
                )
            ],
        }.items()
    }


def add_all(registry):
    add_platforms(registry)
    add_tools(registry)
    add_libraries(registry)
    add_external_libraries(registry)
    add_remote_files(registry)
    return add_git_repos(registry)
