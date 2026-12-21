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

# pylint: disable=redefined-outer-name

import json
import time

import pytest
import requests

from platformio import app, http
from platformio.__main__ import cli as pio_cli
from platformio.account import browser
from platformio.account.client import (
    AccountAlreadyAuthorized,
    AccountClient,
    AccountError,
)
from platformio.account.commands import destroy as destroy_cmd
from platformio.account.commands import login as login_cmd
from platformio.account.commands import password as password_cmd
from platformio.account.commands import register as register_cmd
from platformio.account.commands import token as token_group
from platformio.account.commands import update as update_cmd
from platformio.account.org.commands import token as org_token
from platformio.account.token.commands import create as token_create
from platformio.account.token.commands import list as token_list
from platformio.account.token.commands import revoke as token_revoke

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
    monkeypatch.delenv("CI", raising=False)
    calls = []
    monkeypatch.setattr(
        AccountClient, "login_with_device", lambda _self, on_code: calls.append(on_code)
    )
    return calls


def test_login_cmd_uses_device_login_without_terminal(clirunner, login_calls):
    # CliRunner's input is not a terminal: the user copies the URL
    result = clirunner.invoke(login_cmd.account_login_cmd, [])
    assert result.exit_code == 0, result.output
    assert len(login_calls) == 1
    assert "Successfully logged in!" in result.output


@pytest.mark.parametrize("option", ["-u", "--username", "-p", "--password"])
def test_login_cmd_has_no_password_options(clirunner, login_calls, option):
    result = clirunner.invoke(login_cmd.account_login_cmd, [option, "x"])
    assert result.exit_code == 2
    assert "No such option" in result.output
    assert not login_calls


PRESS_ENTER = "Press Enter to open the page in your browser (or Ctrl+C to cancel)..."
WAITING = "Waiting for the approval... (press Ctrl+C to cancel)"


def _show_device_code(clirunner, monkeypatch, browser_ok, terminal, read_line=None):
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    opened = []
    monkeypatch.setattr(browser, "can_open_browser", lambda: browser_ok)
    monkeypatch.setattr(browser, "stdin_is_terminal", lambda: terminal)
    monkeypatch.setattr(browser.click, "launch", opened.append)
    show = browser.device_code_prompt("To log in", hint="No account yet?")

    def _cmd():
        if read_line:
            # CliRunner sets its own reader when the command starts
            monkeypatch.setattr(browser.click.termui, "visible_prompt_func", read_line)
        show(DEVICE)

    result = clirunner.invoke(browser.click.command()(_cmd), input="\n")
    return result, opened


def test_device_code_prompt(clirunner, monkeypatch):
    result, opened = _show_device_code(
        clirunner, monkeypatch, browser_ok=True, terminal=True
    )
    assert result.exit_code == 0, result.output
    # The page without the code: the user types the code from this terminal,
    # so a link from someone else can't be approved (RFC 8628, 5.4)
    assert result.output.startswith(
        "To log in, open this page in your browser and enter the code ABCD-EFGH:"
    )
    assert "    %s\n" % DEVICE["verification_uri"] in result.output
    assert "user_code=" not in result.output
    assert "Then log in if asked and approve." in result.output
    assert "No account yet?" in result.output
    # The browser opens only after Enter, so it doesn't cover the code first
    assert result.output.index(PRESS_ENTER) < result.output.index(WAITING)
    assert opened == [DEVICE["verification_uri"]]


@pytest.mark.parametrize(
    "browser_ok, terminal", [(True, False), (False, True), (False, False)]
)
def test_device_code_prompt_without_browser_or_terminal(
    clirunner, monkeypatch, browser_ok, terminal
):
    # Nothing to answer the prompt, or no browser here: don't wait for a key,
    # the user opens the shown page themselves
    result, opened = _show_device_code(clirunner, monkeypatch, browser_ok, terminal)
    assert result.exit_code == 0, result.output
    assert PRESS_ENTER not in result.output
    assert WAITING in result.output
    assert not opened


def test_device_code_prompt_cancelled(clirunner, monkeypatch):
    def _ctrl_c(_prompt):
        raise KeyboardInterrupt

    result, opened = _show_device_code(
        clirunner, monkeypatch, browser_ok=True, terminal=True, read_line=_ctrl_c
    )
    assert result.exit_code == 1
    assert "Aborted!" in result.output
    assert WAITING not in result.output
    assert not opened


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
    monkeypatch.setattr(browser.sys, "platform", platform)
    assert browser.can_open_browser() is expected


@pytest.mark.parametrize(
    "command",
    [
        login_cmd.account_login_cmd,
        update_cmd.account_update_cmd,
        password_cmd.account_password_cmd,
        register_cmd.account_register_cmd,
    ],
)
def test_browser_commands_refuse_in_ci(clirunner, device_server, monkeypatch, command):
    monkeypatch.setenv("CI", "true")
    result = clirunner.invoke(command, [])
    assert result.exit_code != 0
    assert "PLATFORMIO_AUTH_TOKEN" in str(result.exception)
    assert not device_server.sent


def test_destroy_cmd_confirms_in_browser(clirunner, device_server, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(browser, "can_open_browser", lambda: False)
    app.set_state_item("account", SESSION)
    device_server.answers.extend(
        [
            _response(200, DEVICE),
            _pending(),
            _response(200, {}),
            _response(200, {}),  # logout
        ]
    )
    result = clirunner.invoke(destroy_cmd.account_destroy_cmd, [], input="y\n")
    assert result.exit_code == 0, result.output
    assert "To delete your account, open this page" in result.output
    assert "User account has been destroyed." in result.output
    assert [
        (r["method"], r["url"].rsplit("/v1", 1)[1]) for r in device_server.sent
    ] == [
        ("POST", "/confirm"),
        ("DELETE", "/account"),
        ("DELETE", "/account"),
        ("POST", "/logout"),
    ]
    assert device_server.sent[1]["data"] == {"device_code": "dc"}
    assert device_server.sent[2]["data"] == {"device_code": "dc"}
    assert app.get_state_item("account") is None


@pytest.mark.parametrize(
    "answer, message",
    [
        (_pending("access_denied"), "The change was not approved."),
        (_pending("expired_token"), "The confirmation expired."),
        (
            _response(
                403,
                {
                    "status": "error",
                    "code": 403,
                    "message": "Confirmed with another account",
                },
            ),
            "Approved with another account. Approve as u,",
        ),
        (
            _response(
                403,
                {
                    "status": "error",
                    "code": 403,
                    "message": "We can not destroy the u account due to 1 "
                    "linked resources from registry",
                },
            ),
            "We can not destroy the u account",
        ),
    ],
)
def test_destroy_cmd_stops_on_error(
    clirunner, device_server, monkeypatch, answer, message
):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(browser, "can_open_browser", lambda: False)
    app.set_state_item("account", SESSION)
    device_server.answers.extend([_response(200, DEVICE), _pending(), answer])
    result = clirunner.invoke(destroy_cmd.account_destroy_cmd, [], input="y\n")
    assert result.exit_code != 0
    assert str(result.exception).startswith(message)
    assert "User account has been destroyed." not in result.output
    assert len(device_server.sent) == 3
    # still logged in: nothing was deleted
    assert app.get_state_item("account") == SESSION


def test_destroy_cmd_refuses_in_ci(clirunner, device_server, monkeypatch):
    monkeypatch.setenv("CI", "true")
    result = clirunner.invoke(destroy_cmd.account_destroy_cmd, [], input="y\n")
    assert result.exit_code != 0
    assert "Run it in a terminal." in str(result.exception)
    assert not device_server.sent


def _sent_routes(device_server):
    return [(r["method"], r["url"].rsplit("/v1", 1)[1]) for r in device_server.sent]


@pytest.fixture
def logged_in(device_server, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(browser, "can_open_browser", lambda: False)
    app.set_state_item("account", SESSION)
    return device_server


def test_token_create_confirms_in_browser(clirunner, logged_in):
    logged_in.answers.extend(
        [_response(200, DEVICE), _pending(), _response(200, {"auth_token": "tok123"})]
    )
    result = clirunner.invoke(
        token_create.token_create_cmd,
        ["--name", "ci", "--scope", "registry:publish", "--scope", "registry:read"],
    )
    assert result.exit_code == 0, result.output
    assert "To create an API token, open this page" in result.output
    assert "\ntok123\n" in result.output
    assert "It is shown only now: store it safely." in result.output
    # the order of the five scopes, not the order of the options
    assert "Scopes: registry:read, registry:publish" in result.output
    assert "Expires: 2024-11-13 (UTC)" in result.output
    assert "Warning" not in result.output
    assert _sent_routes(logged_in) == [
        ("POST", "/confirm"),
        ("POST", "/token"),
        ("POST", "/token"),
    ]
    assert logged_in.sent[2]["data"] == {
        "device_code": "dc",
        "name": "ci",
        "scopes": "registry:read registry:publish",
        "expires_in_days": 365,
    }


def test_token_create_warns_without_registry_read(clirunner, logged_in):
    logged_in.answers.extend(
        [_response(200, DEVICE), _response(200, {"auth_token": "tok123"})]
    )
    result = clirunner.invoke(
        token_create.token_create_cmd,
        ["--name", "ci", "--scope", "registry:publish", "--expires-in-days", "30"],
    )
    assert result.exit_code == 0, result.output
    assert result.output.index(
        'private packages look "not found"'
    ) < result.output.index("open this page")
    assert logged_in.sent[1]["data"]["scopes"] == "registry:publish"
    assert logged_in.sent[1]["data"]["expires_in_days"] == 30


def test_token_create_prompts_for_name(clirunner, logged_in):
    logged_in.answers.extend(
        [_response(200, DEVICE), _response(200, {"auth_token": "tok123"})]
    )
    result = clirunner.invoke(token_create.token_create_cmd, [], input="my laptop\n")
    assert result.exit_code == 0, result.output
    assert "Token name:" in result.output
    assert logged_in.sent[1]["data"]["name"] == "my laptop"
    assert logged_in.sent[1]["data"]["scopes"] == "registry:read"


@pytest.mark.parametrize(
    "args",
    [
        ["--name", ""],
        ["--name", "x" * 101],
        ["--name", "ci", "--scope", "registry:admin"],
        ["--name", "ci", "--expires-in-days", "366"],
        ["--name", "ci", "--expires-in-days", "0"],
        # removed: the browser confirmation needs a person, so no script reads it
        ["--name", "ci", "--json-output"],
    ],
)
def test_token_create_validates_before_confirming(clirunner, logged_in, args):
    result = clirunner.invoke(token_create.token_create_cmd, args)
    assert result.exit_code == 2, result.output
    assert not logged_in.sent


@pytest.mark.parametrize(
    "answer, message",
    [
        (_pending("access_denied"), "The change was not approved."),
        (
            _response(
                400,
                {
                    "status": "error",
                    "code": 400,
                    "message": "You have 50 API tokens, the most there can be: "
                    "revoke a token first",
                },
            ),
            "You have 50 API tokens",
        ),
    ],
)
def test_token_create_stops_on_error(clirunner, logged_in, answer, message):
    logged_in.answers.extend([_response(200, DEVICE), answer])
    result = clirunner.invoke(token_create.token_create_cmd, ["--name", "ci"])
    assert result.exit_code != 0
    assert str(result.exception).startswith(message)
    assert "tok123" not in result.output


def test_token_create_refuses_in_ci(clirunner, device_server, monkeypatch):
    monkeypatch.setenv("CI", "true")
    result = clirunner.invoke(token_create.token_create_cmd, ["--name", "ci"])
    assert result.exit_code != 0
    assert "Run it in a terminal." in str(result.exception)
    assert not device_server.sent


def test_token_list_renders_tokens(clirunner, logged_in):
    logged_in.answers.append(
        _response(
            200,
            [
                {
                    "id": "t2",
                    "name": "",
                    "scopes": ["registry:read"],
                    "created_at": "2026-12-01T10:00:00Z",
                    "expires_at": "2027-12-01T10:00:00Z",
                    "last_used_at": None,
                    "last_used_ip": None,
                    "last_used_client": None,
                },
                {
                    "id": "t1",
                    "name": "old",
                    "scopes": ["registry:read", "registry:publish"],
                    "created_at": "2020-01-01T10:00:00Z",
                    "expires_at": "2021-01-01T10:00:00Z",
                    "last_used_at": "2020-06-02T08:00:00Z",
                    "last_used_ip": "1.2.3.4",
                    "last_used_client": "PlatformIO Core 6.2.0",
                },
            ],
        )
    )
    result = clirunner.invoke(token_list.token_list_cmd, [])
    assert result.exit_code == 0, result.output
    assert _sent_routes(logged_in) == [("GET", "/tokens")]
    lines = result.output.splitlines()
    assert lines[0].split() == [
        "ID",
        "Name",
        "Scopes",
        "Created",
        "Expires",
        "Last",
        "used",
    ]
    assert lines[1].split() == [
        "t2",
        "registry:read",
        "2026-12-01",
        "2027-12-01",
        "never",
    ]
    assert lines[2].split(None, 2)[0] == "t1"
    assert "registry:read, registry:publish" in lines[2]
    assert "2020-01-01  expired" in lines[2]
    assert "2020-06-02 (PlatformIO Core 6.2.0)" in lines[2]


def test_token_list_empty_and_json(clirunner, logged_in):
    logged_in.answers.extend([_response(200, []), _response(200, [{"id": "t1"}])])
    result = clirunner.invoke(token_list.token_list_cmd, [])
    assert result.output.strip() == "You have no API tokens"
    result = clirunner.invoke(token_list.token_list_cmd, ["--json-output"])
    assert json.loads(result.output) == [{"id": "t1"}]


def test_token_revoke(clirunner, logged_in):
    logged_in.answers.append(_response(200, {}))
    result = clirunner.invoke(token_revoke.token_revoke_cmd, ["t1"])
    assert result.exit_code == 0, result.output
    assert "API token t1 revoked." in result.output
    assert _sent_routes(logged_in) == [("DELETE", "/tokens/t1")]


def test_token_revoke_unknown_id(clirunner, logged_in):
    logged_in.answers.append(
        _response(
            404, {"status": "error", "code": 404, "message": "API token not found"}
        )
    )
    result = clirunner.invoke(token_revoke.token_revoke_cmd, ["nope"])
    assert result.exit_code != 0
    assert str(result.exception) == "API token not found"


def test_token_revoke_all_asks_first(clirunner, logged_in):
    logged_in.answers.append(_response(200, {"revoked": 3}))
    result = clirunner.invoke(token_revoke.token_revoke_cmd, ["--all"], input="n\n")
    assert result.exit_code != 0
    assert not logged_in.sent
    result = clirunner.invoke(token_revoke.token_revoke_cmd, ["--all"], input="y\n")
    assert result.exit_code == 0, result.output
    assert "3 API tokens revoked." in result.output
    assert _sent_routes(logged_in) == [("DELETE", "/tokens")]


@pytest.mark.parametrize("args", [[], ["t1", "--all"]])
def test_token_revoke_needs_an_id_or_all(clirunner, logged_in, args):
    result = clirunner.invoke(token_revoke.token_revoke_cmd, args)
    assert result.exit_code == 2
    assert not logged_in.sent


def test_token_group_prints_help_only(clirunner, logged_in):
    result = clirunner.invoke(token_group.account_token_cmd, [])
    assert "create" in result.output and "list" in result.output
    assert "revoke" in result.output
    assert not logged_in.sent
    result = clirunner.invoke(token_group.account_token_cmd, ["-p", "secret"])
    assert result.exit_code == 2
    assert "No such option" in result.output


def test_token_group_is_found_by_the_pio_command(clirunner):
    # through the real entry point: it looks up commands by their `cli.py`
    result = clirunner.invoke(pio_cli, ["--help"])
    assert result.exit_code == 0, result.output
    result = clirunner.invoke(pio_cli, ["account", "token", "--help"])
    assert result.exit_code == 0, result.output
    assert "revoke" in result.output


def test_token_list_without_last_used_client(clirunner, logged_in):
    # accounts no longer sends "last_used_client"
    logged_in.answers.append(
        _response(
            200,
            [
                {
                    "id": "t1",
                    "name": "ci",
                    "scopes": ["registry:read"],
                    "created_at": "2026-12-01T10:00:00Z",
                    "expires_at": "2027-12-01T10:00:00Z",
                    "last_used_at": "2026-12-02T08:00:00Z",
                    "last_used_ip": "1.2.3.4",
                }
            ],
        )
    )
    result = clirunner.invoke(token_list.token_list_cmd, [])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[1].split()[-1] == "2026-12-02"
    assert "Created by" not in result.output


def _error(status_code, message):
    return _response(
        status_code, {"status": "error", "code": status_code, "message": message}
    )


def test_org_token_create_confirms_in_browser(clirunner, logged_in):
    logged_in.answers.extend(
        [_response(200, DEVICE), _pending(), _response(200, {"auth_token": "tok123"})]
    )
    result = clirunner.invoke(
        org_token.org_token_create_cmd,
        [
            "acme",
            "--name",
            "ci",
            "--scope",
            "registry:publish",
            "--scope",
            "registry:read",
        ],
    )
    assert result.exit_code == 0, result.output
    # Keycloak's approval page doesn't say what is approved: the prompt must
    assert (
        "To create an API token for the organization acme, open this page"
        in result.output
    )
    assert "\ntok123\n" in result.output
    assert "Scopes: registry:read, registry:publish" in result.output
    assert _sent_routes(logged_in) == [
        ("POST", "/confirm"),
        ("POST", "/orgs/acme/tokens"),
        ("POST", "/orgs/acme/tokens"),
    ]
    assert logged_in.sent[2]["data"] == {
        "device_code": "dc",
        "name": "ci",
        "scopes": "registry:read registry:publish",
        "expires_in_days": 365,
    }


def test_org_token_create_has_no_account_orgs_scope(clirunner, logged_in):
    result = clirunner.invoke(
        org_token.org_token_create_cmd,
        ["acme", "--name", "ci", "--scope", "account:orgs"],
    )
    assert result.exit_code == 2, result.output
    assert not logged_in.sent
    result = clirunner.invoke(org_token.org_token_create_cmd, ["--help"])
    assert "account:orgs" not in result.output


@pytest.mark.parametrize(
    "answers, message",
    [
        (
            [
                _response(200, DEVICE),
                _error(
                    403,
                    "You do not have permission to create API tokens of the "
                    "organization 'acme'",
                ),
            ],
            "You do not have permission to create API tokens of the "
            "organization 'acme'",
        ),
        (
            [
                _response(200, DEVICE),
                _error(
                    400,
                    "The organization 'acme' has 50 API tokens, the most there "
                    "can be: revoke a token first",
                ),
            ],
            "The organization 'acme' has 50 API tokens",
        ),
        (
            # PLATFORMIO_AUTH_TOKEN holds an API token: accounts refuses the
            # browser confirmation itself
            [
                _error(
                    403,
                    "An API token can't confirm a change. Unset "
                    "PLATFORMIO_AUTH_TOKEN, sign in with `pio account login` and "
                    "try again.",
                )
            ],
            "An API token can't confirm a change.",
        ),
    ],
)
def test_org_token_create_stops_on_error(clirunner, logged_in, answers, message):
    logged_in.answers.extend(answers)
    result = clirunner.invoke(org_token.org_token_create_cmd, ["acme", "--name", "ci"])
    assert result.exit_code != 0
    assert str(result.exception).startswith(message)


def test_org_token_create_refuses_in_ci(clirunner, device_server, monkeypatch):
    monkeypatch.setenv("CI", "true")
    result = clirunner.invoke(org_token.org_token_create_cmd, ["acme", "--name", "ci"])
    assert result.exit_code != 0
    assert str(result.exception).startswith("`pio org token create` needs a web")
    assert not device_server.sent


def test_org_token_list_shows_who_created_each(clirunner, logged_in):
    token = {
        "name": "ci",
        "scopes": ["registry:read"],
        "created_at": "2026-12-01T10:00:00Z",
        "expires_at": "2027-12-01T10:00:00Z",
        "last_used_at": None,
        "last_used_ip": None,
    }
    logged_in.answers.append(
        _response(
            200,
            [
                dict(token, id="t2", created_by="alice"),
                dict(token, id="t1", created_by=None),
            ],
        )
    )
    result = clirunner.invoke(org_token.org_token_list_cmd, ["acme"])
    assert result.exit_code == 0, result.output
    assert _sent_routes(logged_in) == [("GET", "/orgs/acme/tokens")]
    lines = result.output.splitlines()
    assert lines[0].split() == [
        "ID",
        "Name",
        "Scopes",
        "Created",
        "Created",
        "by",
        "Expires",
        "Last",
        "used",
    ]
    assert lines[1].split() == [
        "t2",
        "ci",
        "registry:read",
        "2026-12-01",
        "alice",
        "2027-12-01",
        "never",
    ]
    assert "2026-12-01  (deleted account)  2027-12-01" in lines[2]


def test_org_token_list_empty_json_and_not_owner(clirunner, logged_in):
    logged_in.answers.extend(
        [
            _response(200, []),
            _response(200, [{"id": "t1", "created_by": "alice"}]),
            _error(
                403,
                "You do not have permission to list API tokens of the "
                "organization 'acme'",
            ),
        ]
    )
    result = clirunner.invoke(org_token.org_token_list_cmd, ["acme"])
    assert result.output.strip() == "The organization acme has no API tokens"
    result = clirunner.invoke(org_token.org_token_list_cmd, ["acme", "--json-output"])
    assert json.loads(result.output) == [{"id": "t1", "created_by": "alice"}]
    result = clirunner.invoke(org_token.org_token_list_cmd, ["acme"])
    assert result.exit_code != 0
    assert str(result.exception) == (
        "You do not have permission to list API tokens of the organization 'acme'"
    )


def test_org_token_revoke(clirunner, logged_in):
    logged_in.answers.extend([_response(200, {}), _error(404, "API token not found")])
    result = clirunner.invoke(org_token.org_token_revoke_cmd, ["acme", "t1"])
    assert result.exit_code == 0, result.output
    assert "API token t1 revoked." in result.output
    result = clirunner.invoke(org_token.org_token_revoke_cmd, ["a/b", "t/1"])
    assert str(result.exception) == "API token not found"
    assert _sent_routes(logged_in) == [
        ("DELETE", "/orgs/acme/tokens/t1"),
        ("DELETE", "/orgs/a%2Fb/tokens/t%2F1"),
    ]


def test_org_token_revoke_all_names_the_org(clirunner, logged_in):
    logged_in.answers.append(_response(200, {"revoked": 2}))
    result = clirunner.invoke(
        org_token.org_token_revoke_cmd, ["acme", "--all"], input="n\n"
    )
    assert result.exit_code != 0
    assert "Revoke every API token of the organization acme?" in result.output
    assert not logged_in.sent
    result = clirunner.invoke(
        org_token.org_token_revoke_cmd, ["acme", "--all"], input="y\n"
    )
    assert result.exit_code == 0, result.output
    assert "2 API tokens revoked." in result.output
    assert _sent_routes(logged_in) == [("DELETE", "/orgs/acme/tokens")]


@pytest.mark.parametrize("args", [["acme"], ["acme", "t1", "--all"]])
def test_org_token_revoke_needs_an_id_or_all(clirunner, logged_in, args):
    result = clirunner.invoke(org_token.org_token_revoke_cmd, args)
    assert result.exit_code == 2
    assert not logged_in.sent


def test_org_token_group_is_found_by_the_pio_command(clirunner):
    result = clirunner.invoke(pio_cli, ["org", "token", "--help"])
    assert result.exit_code == 0, result.output
    assert "revoke" in result.output


def test_register_cmd_shows_start_hint(clirunner, device_server, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(browser, "can_open_browser", lambda: False)
    device_server.answers.extend(
        [_response(200, DEVICE), _pending(), _response(200, SESSION)]
    )
    result = clirunner.invoke(register_cmd.account_register_cmd, [])
    assert result.exit_code == 0, result.output
    assert (
        "Choose Register on the page. You set your password after confirming "
        "your email: open the email's link in this same browser."
    ) in result.output


@pytest.mark.parametrize(
    "error, message",
    [
        ("expired_token", "The login code has expired."),
        ("access_denied", "Access was not approved in the browser."),
    ],
)
@pytest.mark.parametrize("command", [register_cmd.account_register_cmd, None])
def test_device_login_ended_hint_is_register_only(
    clirunner, device_server, monkeypatch, command, error, message
):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(browser, "can_open_browser", lambda: False)
    device_server.answers.extend([_response(200, DEVICE), _pending(error)])
    command = command or login_cmd.account_login_cmd
    result = clirunner.invoke(command, [])
    hint = (
        "If you finished registering in another browser or on another device, "
        "run `pio account login`."
    )
    assert result.exit_code != 0
    assert message in str(result.exception)
    assert (hint in str(result.exception)) is (
        command is register_cmd.account_register_cmd
    )
