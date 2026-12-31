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

import json
import os

import pytest

from platformio.commands import platform as cli_platform
from platformio.package.exception import UnknownPackageError
from platformio.package.manager.tool import ToolPackageManager
from platformio.package.version import pepver_to_semver
from platformio.platform.base import PlatformBase
from platformio.platform.exception import IncompatiblePlatform
from platformio.platform.factory import PlatformFactory
from platformio.util import strip_ansi_codes


def test_search(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(
        cli_platform.platform_search, ["arduino", "--json-output"]
    )
    validate_cliresult(result)
    assert [item["name"] for item in json.loads(result.output)] == [
        "atmelavr",
        "teensy",
    ]
    result = clirunner.invoke(cli_platform.platform_search, ["avr"])
    validate_cliresult(result)
    assert "platformio/atmelavr" in result.output
    assert "teensy" not in result.output


def test_show(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(cli_platform.platform_show, ["atmelavr", "--json-output"])
    validate_cliresult(result)
    data = json.loads(result.output)
    assert data["versions"][0] == fake_registry.latest(
        "platform", "platformio/atmelavr"
    )
    assert {board["id"] for board in data["boards"]} == {"uno", "attiny88"}


@pytest.mark.parametrize("spec", ["atmelavr@99.99.99", "unknown-platform"])
def test_install_unknown(clirunner, fake_registry, spec):
    result = clirunner.invoke(cli_platform.platform_install, [spec])
    assert result.exit_code != 0
    assert isinstance(result.exception, UnknownPackageError)


def test_install_update_uninstall(clirunner, validate_cliresult, fake_registry):
    core_dir = os.environ["PLATFORMIO_CORE_DIR"]

    # a version, a version without its packages, a Git repository
    for args in (
        ["atmelavr@2.2.0", "--skip-default-package"],
        ["atmelavr@4.2.0", "--skip-default-package", "--with-package", "tool-avrdude"],
        [
            "https://github.com/platformio/platform-espressif8266.git",
            "--skip-default-package",
        ],
    ):
        result = clirunner.invoke(cli_platform.platform_install, args)
        validate_cliresult(result)
        assert not os.path.isdir(os.path.join(core_dir, "packages"))
    assert sorted(os.listdir(os.path.join(core_dir, "platforms"))) == [
        "atmelavr",
        "atmelavr@2.2.0",
        "espressif8266",
    ]

    result = clirunner.invoke(cli_platform.platform_list, ["--json-output"])
    validate_cliresult(result)
    assert [item["name"] for item in json.loads(result.output)] == [
        "atmelavr",
        "atmelavr",
        "espressif8266",
    ]
    result = clirunner.invoke(cli_platform.platform_list)
    validate_cliresult(result)
    assert all(
        s in result.output for s in ("atmelavr @ 4.2.0", "espressif8266 @ 4.2.1+sha.")
    )

    # the detached 2.2.0 and the up-to-date repository are not reported
    result = clirunner.invoke(
        cli_platform.platform_update, ["--dry-run", "--json-output"]
    )
    validate_cliresult(result)
    latest = fake_registry.latest("platform", "platformio/atmelavr")
    assert [
        (item["name"], item["version"], item["versionLatest"])
        for item in json.loads(result.output)
    ] == [("atmelavr", "4.2.0", latest)]

    result = clirunner.invoke(cli_platform.platform_update, ["atmelavr"])
    validate_cliresult(result)
    output = strip_ansi_codes(result.output)
    assert "Removing atmelavr @ 4.2.0" in output
    assert "Platform Manager: Installing platformio/atmelavr @ %s" % latest in output

    # nothing to report: the platform and its packages are the latest
    result = clirunner.invoke(cli_platform.platform_install, ["atmelavr"])
    validate_cliresult(result)
    assert ToolPackageManager().get_package("toolchain-atmelavr")
    result = clirunner.invoke(
        cli_platform.platform_update, ["atmelavr", "--dry-run", "--json-output"]
    )
    validate_cliresult(result)
    assert not json.loads(result.output)

    result = clirunner.invoke(
        cli_platform.platform_uninstall, ["atmelavr@2.2.0", "atmelavr", "espressif8266"]
    )
    validate_cliresult(result)
    assert not os.listdir(os.path.join(core_dir, "platforms"))


@pytest.mark.parametrize("core_version", ["7.0.0b1", "7.0.0"])
@pytest.mark.parametrize(
    "requirement,compatible",
    # Core 7 runs dev-platforms made for Core 2 and later
    [
        ("^6", True),
        (">=6.2.0-0", True),
        ("^5", True),
        ("^3", True),
        (">=4,<5", True),
        ("^1", False),
        ("^99", False),
    ],
)
def test_engines(tmp_path, monkeypatch, core_version, requirement, compatible):
    monkeypatch.setattr(PlatformBase, "CORE_SEMVER", pepver_to_semver(core_version))
    (tmp_path / "platform.json").write_text(
        json.dumps(
            {
                "name": "test",
                "version": "1.0.0",
                "engines": {"platformio": requirement},
            }
        )
    )
    platform = PlatformFactory.new(str(tmp_path))
    if compatible:
        assert platform.ensure_engine_compatible()
        return
    with pytest.raises(IncompatiblePlatform):
        platform.ensure_engine_compatible()


def test_missing_header_hint(capsys):
    PlatformBase._echo_missed_dependency(  # pylint: disable=protected-access
        "Adafruit_Sensor.h"
    )
    err = capsys.readouterr().err
    assert 'pio pkg search "header:Adafruit_Sensor.h"' in err
    assert "https://registry.piolabs.com/search?q=header:Adafruit_Sensor.h" in err
