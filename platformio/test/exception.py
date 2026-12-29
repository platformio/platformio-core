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

from platformio.exception import PlatformioException, UserSideException


class UnitTestError(PlatformioException):
    pass


class TestDirNotExistsError(UnitTestError, UserSideException):
    MESSAGE = (
        "A test folder '{0}' does not exist.\nPlease create 'test' "
        "directory in the project root and put a test suite.\n"
        "More details about Unit "
        "Testing: https://docs.piolabs.com/unit-testing"
    )


class UnitTestSuiteError(UnitTestError):
    pass


class UnitTestTimeoutError(UnitTestError):
    MESSAGE = (
        "No output from the test program for {0} seconds. Use `pio test -v` to see "
        "its output. If a test needs more time, increase the `test_timeout` option "
        "in `platformio.ini` (0 turns it off)."
    )
