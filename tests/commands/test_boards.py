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

from platformio.commands.boards import cli as cmd_boards
from platformio.package.commands.install import package_install_cmd


def test_registry_boards(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(cmd_boards, ["mbed", "--json-output"])
    validate_cliresult(result)
    boards = json.loads(result.output)
    assert [board["id"] for board in boards] == ["teensy31"]
    assert set(boards[0]) >= {"fcpu", "frameworks", "id", "mcu", "name", "platform"}

    result = clirunner.invoke(cmd_boards, ["atmelavr"])
    validate_cliresult(result)
    assert "Platform: atmelavr" in result.output
    assert "ATMEGA328P" in result.output
    assert "teensy" not in result.output


def test_installed_boards(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(
        package_install_cmd, ["-g", "-p", "atmelavr", "--skip-dependencies"]
    )
    validate_cliresult(result)
    result = clirunner.invoke(cmd_boards, ["--installed", "--json-output"])
    validate_cliresult(result)
    assert {board["id"] for board in json.loads(result.output)} == {"uno", "attiny88"}
    # an installed board is not listed twice
    result = clirunner.invoke(cmd_boards, ["--json-output"])
    validate_cliresult(result)
    assert len(json.loads(result.output)) == 3
