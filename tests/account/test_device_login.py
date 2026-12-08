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
    AccountAlreadyAuthorized,
    AccountClient,
    AccountError,
)
from platformio.account.commands import login as login_cmd

DEVICE = {
    "device_code": "dc",
    "user_code": "ABCD-EFGH",
    "verification_uri": "https://auth.example.com/device",
    "verification_uri_complete": "https://auth.example.com/device?user_code=ABCD-EFGH",
    "expires_in": 600,
    "interval": 5,
}
SESSION = {
    "auth": {
        "access_token": "a",
        "access_token_expire": 2_000_000_000,
        "expires_in": 780,
        "refresh_token": "r",
    },
    "username": "u",
    "email": "e",
}


def _response(status_code, body):
    response = requests.Response()
    response.status_code = status_code
    response._content = (  # pylint: disable=protected-access
        body if isinstance(body, str) else json.dumps(body)
    ).encode()
    return response


def _pending(error="authorization_pending"):
    return _response(
        400, {"status": "error", "code": 400, "error": error, "message": error}
    )


@pytest.fixture
def device_server(func_isolated_pio_core, tmp_path, monkeypatch):
    """Answers requests from a list, in order; time only moves in sleep()"""
    # pylint: disable=unused-argument
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(http, "_internet_on", lambda: True)
    clock = {"now": 1000.0}
    sleeps = []
    sent = []
    answers = []

    def _sleep(seconds):
        sleeps.append(seconds)
        clock["now"] += seconds

    def _request(_session, method, url, **kwargs):
        sent.append({"method": method.upper(), "url": url, "data": kwargs.get("data")})
        return answers.pop(0)

    monkeypatch.setattr(time, "sleep", _sleep)
    monkeypatch.setattr(time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(time, "time", lambda: 1_700_000_000 + clock["now"])
    monkeypatch.setattr(http.HTTPSession, "request", _request)

    class Server:  # pylint: disable=too-few-public-methods
        def __init__(self):
            self.sleeps = sleeps
            self.sent = sent
            self.answers = answers

    return Server()


def test_device_login_polls_until_approved(device_server):
    device_server.answers.extend(
        [_response(200, DEVICE), _pending(), _pending(), _response(200, SESSION)]
    )
    shown = []
    result = AccountClient().login_with_device(shown.append)

    assert shown == [DEVICE]
    assert [r["url"].rsplit("/v1", 1)[1] for r in device_server.sent] == [
        "/login/device",
        "/login/device/token",
        "/login/device/token",
        "/login/device/token",
    ]
    assert all(r["method"] == "POST" for r in device_server.sent)
    assert device_server.sent[1]["data"] == {"device_code": "dc"}
    assert device_server.sleeps == [5, 5, 5]
    assert result["auth"]["access_token"] == "a"
    stored = app.get_state_item("account")
    assert stored["auth"]["access_token"] == "a"
    # stored through the same helper as the other logins
    assert stored["auth"]["access_token_local_expire"] == int(time.time()) + 780


def test_device_login_slows_down(device_server):
    device_server.answers.extend(
        [
            _response(200, DEVICE),
            _pending("slow_down"),
            _pending(),
            _response(200, SESSION),
        ]
    )
    AccountClient().login_with_device(lambda _: None)
    assert device_server.sleeps == [5, 10, 10]


@pytest.mark.parametrize(
    "error, message",
    [
        ("access_denied", "Access was not approved in the browser"),
        ("expired_token", "The login code has expired"),
        ("invalid_grant", "Device code not valid"),
    ],
)
def test_device_login_stops_on_error(device_server, error, message):
    device_server.answers.extend(
        [
            _response(200, DEVICE),
            _pending(),
            _response(
                400,
                {
                    "status": "error",
                    "code": 400,
                    "error": error,
                    "message": "Device code not valid",
                },
            ),
        ]
    )
    with pytest.raises(AccountError, match=message):
        AccountClient().login_with_device(lambda _: None)
    assert len(device_server.sent) == 3
    assert app.get_state_item("account") is None


def test_device_login_stops_when_code_expires(device_server):
    device = dict(DEVICE, expires_in=12)
    device_server.answers.extend([_response(200, device), _pending(), _pending()])
    with pytest.raises(AccountError, match="The login code has expired"):
        AccountClient().login_with_device(lambda _: None)
    # polled at 5 and 10 s, gave up at 15 s without a third request
    assert len(device_server.sent) == 3
    assert device_server.sleeps == [5, 5, 5]


def test_device_login_server_error_stops(device_server):
    device_server.answers.extend(
        [
            _response(200, DEVICE),
            _response(500, {"status": "error", "code": 500, "message": "Boom"}),
        ]
    )
    with pytest.raises(AccountError, match="Boom"):
        AccountClient().login_with_device(lambda _: None)


@pytest.mark.parametrize(
    "status, body, message",
    [
        (404, "Not Found", "Login in a browser is not available now"),
        (429, "<html>Too Many Requests</html>", "Too many login attempts"),
    ],
)
def test_device_login_cannot_start(device_server, status, body, message):
    device_server.answers.append(_response(status, body))
    shown = []
    with pytest.raises(AccountError, match=message):
        AccountClient().login_with_device(shown.append)
    assert not shown
    assert len(device_server.sent) == 1


def test_device_login_when_already_logged_in(device_server):
    app.set_state_item("account", SESSION)
    with pytest.raises(AccountAlreadyAuthorized):
        AccountClient().login_with_device(lambda _: None)
    assert not device_server.sent


@pytest.fixture
def login_calls(func_isolated_pio_core, monkeypatch):
    # pylint: disable=unused-argument
    calls = []
    monkeypatch.setattr(
        AccountClient,
        "login_with_device",
        lambda _self, on_code: calls.append(("device", on_code)),
    )
    monkeypatch.setattr(
        AccountClient,
        "login",
        lambda _self, username, password: calls.append(
            ("password", username, password)
        ),
    )
    return calls


def test_login_cmd_without_options_uses_device_login(
    clirunner, login_calls, monkeypatch
):
    monkeypatch.setattr(login_cmd, "has_terminal", lambda: True)
    result = clirunner.invoke(login_cmd.account_login_cmd, [])
    assert result.exit_code == 0, result.output
    assert login_calls == [("device", login_cmd.show_device_code)]
    assert "Successfully logged in!" in result.output


def test_login_cmd_without_terminal_reads_password(clirunner, login_calls, monkeypatch):
    # CI and scripts that pipe the username and password keep working
    monkeypatch.setattr(login_cmd, "has_terminal", lambda: False)
    result = clirunner.invoke(login_cmd.account_login_cmd, [], input="u\np\n")
    assert result.exit_code == 0, result.output
    assert login_calls == [("password", "u", "p")]


def test_login_cmd_with_options_uses_password(clirunner, login_calls):
    result = clirunner.invoke(
        login_cmd.account_login_cmd, ["--username", "u", "--password", "p"]
    )
    assert result.exit_code == 0, result.output
    assert login_calls == [("password", "u", "p")]


def test_login_cmd_prompts_for_the_missing_password(clirunner, login_calls):
    result = clirunner.invoke(login_cmd.account_login_cmd, ["-u", "u"], input="p\n")
    assert result.exit_code == 0, result.output
    assert login_calls == [("password", "u", "p")]


def test_login_cmd_prompts_for_the_missing_username(clirunner, login_calls):
    result = clirunner.invoke(login_cmd.account_login_cmd, ["-p", "p"], input="u\n")
    assert result.exit_code == 0, result.output
    assert login_calls == [("password", "u", "p")]


def test_show_device_code(clirunner, monkeypatch):
    # pylint: disable=unused-argument
    opened = []
    monkeypatch.setattr(login_cmd, "can_open_browser", lambda: True)
    monkeypatch.setattr(login_cmd.click, "launch", opened.append)
    result = clirunner.invoke(
        login_cmd.click.command()(lambda: login_cmd.show_device_code(DEVICE))
    )
    assert DEVICE["verification_uri_complete"] in result.output
    assert "ABCD-EFGH" in result.output
    assert "approve access" in result.output
    assert opened == [DEVICE["verification_uri_complete"]]


@pytest.mark.parametrize(
    "platform, env, expected",
    [
        ("darwin", {}, True),
        ("win32", {}, True),
        ("linux", {"DISPLAY": ":0"}, True),
        ("linux", {"WAYLAND_DISPLAY": "wayland-0"}, True),
        ("linux", {}, False),
        ("darwin", {"SSH_CONNECTION": "1.2.3.4 22 5.6.7.8 22"}, False),
        ("linux", {"DISPLAY": ":0", "SSH_TTY": "/dev/pts/0"}, False),
    ],
)
def test_can_open_browser(monkeypatch, platform, env, expected):
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "SSH_CONNECTION", "SSH_TTY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(login_cmd.sys, "platform", platform)
    assert login_cmd.can_open_browser() is expected
