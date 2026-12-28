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

from platformio.account.client import AccountClient
from platformio.account.commands.show import account_show_cmd


def test_show_plan(clirunner, validate_cliresult, monkeypatch):
    monkeypatch.setattr(
        AccountClient,
        "get_account_info",
        lambda *_, **__: {
            "profile": {"username": "jdoe"},
            "packages": [{"name": "Community", "description": "Free plan"}],
        },
    )
    result = clirunner.invoke(account_show_cmd)
    validate_cliresult(result)
    assert "Plan\n====\n\nCommunity\n" in result.output
    assert "Packages" not in result.output
