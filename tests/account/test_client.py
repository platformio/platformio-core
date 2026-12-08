# Copyright (c) 2014-present PlatformIO <contact@platformio.org>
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

import pytest

from platformio import app
from platformio.account.client import AccountClient, AccountError

SESSION = {"auth": {"access_token": "a", "refresh_token": "r"}, "email": "e"}


def test_change_password_deletes_local_session(
    func_isolated_pio_core, monkeypatch
):  # pylint: disable=unused-argument
    monkeypatch.setattr(AccountClient, "fetch_json_data", lambda *_, **__: {})
    app.set_state_item("account", SESSION)
    AccountClient().change_password("old", "new")
    assert app.get_state_item("account") is None


def test_change_password_failure_keeps_local_session(
    func_isolated_pio_core, monkeypatch
):  # pylint: disable=unused-argument
    def _fail(*_, **__):
        raise AccountError("Invalid user password")

    monkeypatch.setattr(AccountClient, "fetch_json_data", _fail)
    app.set_state_item("account", SESSION)
    with pytest.raises(AccountError):
        AccountClient().change_password("wrong", "new")
    assert app.get_state_item("account") == SESSION
