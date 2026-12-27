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

import math
import re

from platformio.package.commands.search import package_search_cmd
from tests.fake_registry import SEARCH_LIMIT


def test_pagination(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(package_search_cmd, [""])
    validate_cliresult(result)
    match = re.search(r"Found (\d+) packages \(page 1 of (\d+)\)", result.output)
    assert math.ceil(int(match.group(1)) / SEARCH_LIMIT) == int(match.group(2)) > 1
    assert result.output.count("Published on") == SEARCH_LIMIT

    result = clirunner.invoke(package_search_cmd, ["", "-p", "2"])
    validate_cliresult(result)
    assert "(page 2 of" in result.output


def test_query_and_sorting(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(
        package_search_cmd, ["type:library OneWire", "-s", "popularity"]
    )
    validate_cliresult(result)
    assert "paulstoffregen/OneWire" in result.output
    assert "Library • 2.3.8 • Published on" in result.output
    assert "sort=popularity" in fake_registry.requests[-1]


def test_not_found(clirunner, validate_cliresult, fake_registry):
    result = clirunner.invoke(package_search_cmd, ["name:unknown-package"])
    validate_cliresult(result)
    assert "Nothing has been found" in result.output
