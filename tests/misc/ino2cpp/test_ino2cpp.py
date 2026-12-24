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

import os
import re
import sys

import pytest

from platformio.commands.ci import cli as cmd_ci

EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples")


@pytest.mark.skipif(
    sys.platform == "darwin",
    reason="the converter needs GCC, `gcc` is Clang on macOS; see test_avr.py",
)
@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
@pytest.mark.parametrize(
    "example,warnings",
    [
        # the converted file reports the lines of the sketch
        (
            "basic",
            [
                ("basic.ino:16", "Line number is 16"),
                ("basic.ino:46", "Line number is 46"),
            ],
        ),
        ("multifiles", []),
        ("strmultilines", [("main.ino:75", "Line 75")]),
    ],
)
def test_example(clirunner, validate_cliresult, example, warnings):
    result = clirunner.invoke(
        cmd_ci, [os.path.join(EXAMPLES_DIR, example), "-b", "host_one"]
    )
    validate_cliresult(result)
    for location, message in warnings:
        assert re.search(
            r'%s:\d+: warning: #warning "%s"' % (re.escape(location), message),
            result.output,
        ), result.output
