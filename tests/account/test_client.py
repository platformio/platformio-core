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


@pytest.fixture
def login_code_requests(func_isolated_pio_core, tmp_path, monkeypatch):
    # pylint: disable=unused-argument
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(http, "_internet_on", lambda: True)
    sent = []
    answer = {"response": _response(200, json.dumps(SESSION))}

    def _request(_session, method, url, **kwargs):
        sent.append({"method": method, "url": url, "data": kwargs.get("data")})
        return answer["response"]

    monkeypatch.setattr(http.HTTPSession, "request", _request)

    def _answer(response):
        answer["response"] = response

    return sent, _answer


def test_login_with_code_sends_code_verifier(login_code_requests):
    sent, _ = login_code_requests
    result = AccountClient().login_with_code(
        "client", "code", "http://localhost/cb", code_verifier="v" * 43
    )
    assert result == SESSION
    assert app.get_state_item("account") == SESSION
    assert len(sent) == 1
    assert sent[0]["method"].upper() == "POST"
    assert sent[0]["url"].endswith("/v1/login/code")
    assert sent[0]["data"] == {
        "client_id": "client",
        "code": "code",
        "redirect_uri": "http://localhost/cb",
        "code_verifier": "v" * 43,
    }


def test_login_with_code_without_verifier_omits_field(login_code_requests):
    sent, _ = login_code_requests
    AccountClient().login_with_code("client", "code", "http://localhost/cb")
    assert sent[0]["data"] == {
        "client_id": "client",
        "code": "code",
        "redirect_uri": "http://localhost/cb",
    }


def test_login_with_code_rejected(login_code_requests):
    _, answer = login_code_requests
    answer(_response(401, '{"message": "Code not valid"}'))
    with pytest.raises(AccountError, match="Code not valid"):
        AccountClient().login_with_code(
            "client", "code", "http://localhost/cb", code_verifier="v" * 43
        )
    assert app.get_state_item("account") is None


NOW = 1_000_000


@pytest.fixture
def token_requests(func_isolated_pio_core, tmp_path, monkeypatch):
    # pylint: disable=unused-argument
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(http, "_internet_on", lambda: True)
    monkeypatch.setattr(time, "time", lambda: NOW)
    sent = []
    answer = {}

    def _request(_session, method, url, **kwargs):
        sent.append({"method": method, "url": url, "data": kwargs.get("data")})
        return answer["response"]

    monkeypatch.setattr(http.HTTPSession, "request", _request)

    def _answer(response):
        answer["response"] = response

    return sent, _answer


def _login_result(access_token, expires_in=None):
    auth = {
        "access_token": access_token,
        "access_token_expire": NOW + 780,
        "refresh_token": "r2",
    }
    if expires_in is not None:
        auth["expires_in"] = expires_in
    return {"auth": auth, "email": "e"}


def _session(access_token_expire, local_expire=None):
    auth = {
        "access_token": "a",
        "access_token_expire": access_token_expire,
        "refresh_token": "r",
    }
    if local_expire is not None:
        auth["access_token_local_expire"] = local_expire
    return {"auth": auth, "email": "e"}


@pytest.mark.parametrize(
    "login",
    [
        lambda client: client.login("user", "pass"),
        lambda client: client.login_with_code("client", "code", "http://localhost"),
    ],
    ids=["login", "login-with-code"],
)
def test_login_stores_local_expire(token_requests, login):
    _, answer = token_requests
    answer(_response(200, json.dumps(_login_result("a2", expires_in=780))))
    login(AccountClient())
    auth = app.get_state_item("account")["auth"]
    assert auth["access_token_local_expire"] == NOW + 780
    assert auth["access_token_expire"] == NOW + 780


def test_refresh_stores_local_expire(token_requests):
    _, answer = token_requests
    app.set_state_item("account", _session(NOW - 1))
    answer(_response(200, json.dumps(_login_result("a2", expires_in=780))))
    assert AccountClient().fetch_authentication_token() == "a2"
    auth = app.get_state_item("account")["auth"]
    assert auth["access_token_local_expire"] == NOW + 780


def test_login_without_expires_in_stores_no_local_expire(token_requests):
    _, answer = token_requests
    answer(_response(200, json.dumps(_login_result("a2"))))
    AccountClient().login("user", "pass")
    assert app.get_state_item("account") == _login_result("a2")


def test_clock_behind_refreshes_by_local_expire(token_requests):
    sent, answer = token_requests
    app.set_state_item("account", _session(NOW + 3600, local_expire=NOW - 1))
    answer(_response(200, json.dumps(_login_result("a2", expires_in=780))))
    assert AccountClient().fetch_authentication_token() == "a2"
    assert len(sent) == 1


def test_clock_ahead_keeps_token_by_local_expire(token_requests):
    sent, _ = token_requests
    app.set_state_item("account", _session(NOW - 3600, local_expire=NOW + 600))
    assert AccountClient().fetch_authentication_token() == "a"
    assert not sent


@pytest.mark.parametrize(
    "session",
    [_session(NOW + 3600, local_expire=NOW + 59), _session(NOW + 59)],
    ids=["local-expire", "server-expire"],
)
def test_refreshes_a_minute_early(token_requests, session):
    sent, answer = token_requests
    app.set_state_item("account", session)
    answer(_response(200, json.dumps(_login_result("a2", expires_in=780))))
    assert AccountClient().fetch_authentication_token() == "a2"
    assert len(sent) == 1
