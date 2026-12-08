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

# pylint: disable=redefined-outer-name

import json
import time

import pytest
import requests

from platformio import app, http
from platformio.account.client import (
    AccountClient,
    AccountError,
    AccountNotAuthorized,
    AccountServiceUnavailable,
)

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


EXPIRED_SESSION = {
    "auth": {
        "access_token": "a",
        "access_token_expire": 1,
        "refresh_token": "r",
    },
    "email": "e",
}


def _response(status_code, body):
    response = requests.Response()
    response.status_code = status_code
    response._content = body.encode()  # pylint: disable=protected-access
    return response


@pytest.fixture
def refresh_answers(func_isolated_pio_core, tmp_path, monkeypatch):
    # pylint: disable=unused-argument
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(http, "_internet_on", lambda: True)
    app.set_state_item("account", EXPIRED_SESSION)

    def _answer(answer):
        def _request(*_, **__):
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(http.HTTPSession, "request", _request)

    return _answer


def test_refresh_rejected_deletes_local_session(refresh_answers):
    refresh_answers(
        _response(
            403,
            '{"message": "Authorization session has been expired. Please, re-login."}',
        )
    )
    with pytest.raises(AccountNotAuthorized):
        AccountClient().fetch_authentication_token()
    assert app.get_state_item("account") is None


@pytest.mark.parametrize(
    "answer",
    [
        _response(503, '{"message": "Service temporarily unavailable"}'),
        requests.exceptions.ConnectionError("Network is unreachable"),
    ],
    ids=["503", "connection-error"],
)
def test_refresh_transient_failure_keeps_local_session(refresh_answers, answer):
    refresh_answers(answer)
    with pytest.raises(AccountServiceUnavailable):
        AccountClient().fetch_authentication_token()
    assert app.get_state_item("account") == EXPIRED_SESSION


def test_refresh_success_stores_new_session(refresh_answers):
    new_session = {
        "auth": {
            "access_token": "a2",
            "access_token_expire": int(time.time()) + 3600,
            "refresh_token": "r2",
        },
        "email": "e",
    }
    refresh_answers(_response(200, json.dumps(new_session)))
    assert AccountClient().fetch_authentication_token() == "a2"
    assert app.get_state_item("account") == new_session
