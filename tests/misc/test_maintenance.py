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

from time import time

import pytest

from platformio import __version__, app, maintenance
from platformio.__main__ import cli as cli_pio
from platformio.commands import upgrade as cmd_upgrade
from platformio.util import strip_ansi_codes


@pytest.mark.parametrize(
    "current,latest",
    [("3.0.0-a1", "99.0.0a1"), ("2.11.0", "98.0.0")],
    ids=["development", "stable"],
)
def test_check_pio_upgrade(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    clirunner, fake_registry, validate_cliresult, monkeypatch, current, latest
):
    monkeypatch.setattr(maintenance, "__version__", current)
    monkeypatch.setattr(cmd_upgrade, "VERSION", current.split(".", 3))
    interval = int(app.get_setting("check_platformio_interval")) * 3600 * 24
    app.set_state_item("last_check", {"platformio_upgrade": time() - interval - 1})
    result = clirunner.invoke(cli_pio, ["platform", "list"])
    validate_cliresult(result)
    assert "There is a new version %s" % latest in strip_ansi_codes(result.output)
    assert "Please upgrade" in result.output


def test_after_upgrade(clirunner, fake_registry, validate_cliresult):
    app.set_state_item("last_version", "6.1.0")
    app.set_state_item("telemetry", {"old": True})
    app.delete_state_item("created_at")
    result = clirunner.invoke(cli_pio, ["platform", "list"])
    validate_cliresult(result)
    assert "has been successfully upgraded to %s" % __version__ in result.output
    assert app.get_state_item("last_version") == __version__
    # the state is migrated
    assert app.get_state_item("telemetry") is None
    assert app.get_state_item("created_at")
    # once
    result = clirunner.invoke(cli_pio, ["platform", "list"])
    assert "upgraded" not in result.output


def test_older_core_after_newer(clirunner, fake_registry, validate_cliresult):
    app.set_state_item("last_version", "99.0.0")
    result = clirunner.invoke(cli_pio, ["platform", "list"])
    validate_cliresult(result)
    assert "Obsolete PIO Core v%s is used" % __version__ in result.output
    assert app.get_state_item("last_version") == "99.0.0"
