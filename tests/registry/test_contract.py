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

"""The live registry: Core still works with it, and the fake one still matches it."""

import os

import pytest

from platformio.package.commands.exec import package_exec_cmd
from platformio.package.commands.install import package_install_cmd
from platformio.package.commands.search import package_search_cmd
from platformio.package.commands.show import package_show_cmd
from platformio.package.commands.uninstall import package_uninstall_cmd
from platformio.package.commands.update import package_update_cmd
from platformio.package.manager.library import LibraryPackageManager
from platformio.registry.client import RegistryClient

pytestmark = pytest.mark.registry


def test_package_lifecycle(clirunner, validate_cliresult, func_isolated_pio_core):
    # pylint: disable=unused-argument
    def run(command, *args):
        result = clirunner.invoke(
            command, list(args), obj=dict(force_click_stream=True)
        )
        validate_cliresult(result)
        return result.output

    def installed():
        return {
            pkg.metadata.name: pkg.metadata.version
            for pkg in LibraryPackageManager().get_installed()
        }

    assert "bblanchon/ArduinoJson" in run(package_search_cmd, "ArduinoJson")
    assert "5.13.4" in run(package_show_cmd, "bblanchon/ArduinoJson@5.13.4")

    # a library by requirements, one with a dependency, a repository
    run(
        package_install_cmd,
        *("-g", "-l", "bblanchon/ArduinoJson@^5"),
        *("-l", "milesburton/DallasTemperature@^3.9.1"),
        *("-l", "https://github.com/bblanchon/ArduinoJson.git#v6.19.0"),
    )
    assert set(installed()) == {"ArduinoJson", "DallasTemperature", "OneWire"}
    run(package_uninstall_cmd, "-g", "-l", "milesburton/DallasTemperature")
    run(package_update_cmd, "-g", "-l", "bblanchon/ArduinoJson")
    assert set(installed()) == {"ArduinoJson"}
    assert installed()["ArduinoJson"].major > 5

    # a binary for this system
    output = run(
        package_exec_cmd,
        *("-p", "platformio/tool-openocd", "--", "openocd", "--version"),
    )
    assert "Open On-Chip Debugger" in output


def _shape(value):
    """Types of the fields, those of the first item for a list"""
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_shape(value[0])] if value else []
    return type(value).__name__


def _assert_has(live, fake, path):
    """Everything in the fake answer is in the live one, of the same type"""
    if isinstance(fake, dict):
        for key, item in fake.items():
            assert key in live, "%s.%s is only in the fake registry" % (path, key)
            _assert_has(live[key], item, "%s.%s" % (path, key))
    elif isinstance(fake, list):
        assert isinstance(live, list), path
        if fake:
            assert live, "%s is empty in the live registry" % path
            _assert_has(live[0], fake[0], path + "[]")
    else:
        assert live == fake, path


def _fetch_answers():
    client = RegistryClient()
    return {
        "package": client.get_package("platform", "platformio", "atmelavr"),
        "library": client.get_package("library", "bblanchon", "ArduinoJson"),
        "search": client.list_packages(
            qualifiers={"names": "arduinojson", "types": "library"}
        ),
        "boards": [
            item
            for item in client.fetch_json_data("get", "/v2/boards")
            if item["id"] == "uno"
        ],
        "platforms": [
            item
            for item in client.fetch_json_data("get", "/v2/platforms")
            if item["name"] == "atmelavr"
        ],
        "lib_search": client.fetch_json_data(
            "get", "/v2/lib/search", params={"query": "ArduinoJson"}
        ),
        "lib_info": client.fetch_json_data("get", "/v2/lib/info/64"),
        "lib_stats": client.fetch_json_data("get", "/v2/lib/stats"),
        "unknown": client.get_package("tool", "platformio", "no-such-package"),
    }


@pytest.fixture(name="live_answers")
def fixture_live_answers(monkeypatch, tmp_path):
    # before `fake_registry` replaces the network
    with monkeypatch.context() as patch:
        patch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path / "live"))
        return _fetch_answers()


def test_fake_registry_matches(live_answers, fake_registry):
    # pylint: disable=unused-argument
    assert os.environ["PLATFORMIO_CACHE_DIR"].endswith(".cache")
    for name, fake in _fetch_answers().items():
        _assert_has(_shape(live_answers[name]), _shape(fake), name)
