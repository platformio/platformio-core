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

import base64
import hashlib
import threading
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlencode, urlparse

import click
import pytest

from platformio import app
from platformio.account import browser
from platformio.account import pages as account_pages
from platformio.account.client import AccountClient
from platformio.account.commands import forgot as forgot_cmd
from platformio.account.commands import password as password_cmd
from platformio.account.commands import update as update_cmd
from platformio.registry.access.validate import validate_client


def _query(url):
    return {key: values[0] for key, values in parse_qs(urlparse(url).query).items()}


def _come_back(url, **params):
    """What the browser does when the user is done on the page"""
    query = _query(url)
    redirect = "%s?%s" % (query["redirect_uri"], urlencode(params))
    try:
        with urllib.request.urlopen(redirect, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code


def test_action_url():
    action = account_pages.AccountAction("update-password")
    url = action.url()
    action.wait(0)
    # only the account service's host: it sends the browser on to sign-in
    assert url.startswith("https://api.accounts.piolabs.com/v1/pages/update-password?")
    query = _query(url)
    verifier_free = {
        key: value
        for key, value in query.items()
        if key not in ("state", "code_challenge", "redirect_uri")
    }
    assert verifier_free == {
        "client_id": "pio-user-api",
        "response_type": "code",
        "scope": "openid",
        "code_challenge_method": "S256",
    }
    assert query["state"] == action.state
    assert query["redirect_uri"] == action.redirect_uri
    assert urlparse(action.redirect_uri).hostname == "127.0.0.1"
    # a S256 challenge: 32 bytes, base64url without padding
    assert len(base64.urlsafe_b64decode(query["code_challenge"] + "=")) == len(
        hashlib.sha256().digest()
    )


def test_action_waits_for_its_own_state():
    action = account_pages.AccountAction("update-password")
    url = action.url()
    statuses = []

    def _browser():
        statuses.append(_come_back(url, state="other", code="c"))
        statuses.append(
            _come_back(url, state=action.state, code="c", kc_action_status="success")
        )

    thread = threading.Thread(target=_browser)
    thread.start()
    result = action.wait(30)
    thread.join()
    assert statuses == [404, 200]
    assert result == {"state": action.state, "code": "c", "kc_action_status": "success"}
    assert account_pages.check_result(result) is True


def test_action_gives_up_after_the_wait():
    action = account_pages.AccountAction("update-password")
    assert action.wait(0) is None
    assert account_pages.check_result(None) is False


@pytest.mark.parametrize(
    "result, message",
    [
        ({"kc_action_status": "cancelled"}, "The change was cancelled."),
        ({"error": "access_denied"}, "The change was cancelled."),
        (
            {"kc_action_status": "error", "error_description": "Boom"},
            "The change failed: Boom",
        ),
    ],
)
def test_check_result_errors(result, message):
    with pytest.raises(account_pages.AccountActionError) as excinfo:
        account_pages.check_result(result)
    assert str(excinfo.value) == message


@pytest.fixture
def pages(func_isolated_pio_core, monkeypatch):
    # pylint: disable=unused-argument
    """Commands open pages; the browser comes back with ``answer``"""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(browser, "can_open_browser", lambda: True)
    opened = []
    refreshed = []
    answer = {"kc_action_status": "success"}

    def _launch(url):
        opened.append(url)
        if "state" in _query(url):
            params = dict(answer, state=_query(url)["state"], code="c")
            threading.Thread(target=_come_back, args=(url,), kwargs=params).start()

    monkeypatch.setattr(browser.click, "launch", _launch)
    monkeypatch.setattr(
        AccountClient,
        "get_account_info",
        lambda _self, offline=False, refresh=False: refreshed.append(refresh),
    )

    class Pages:  # pylint: disable=too-few-public-methods
        def __init__(self):
            self.opened = opened
            self.refreshed = refreshed
            self.answer = answer

    return Pages()


def _page(url):
    return urlparse(url).path


@pytest.mark.parametrize(
    "args, page, message",
    [([], "/v1/pages/update-profile", "Profile successfully updated!")],
)
def test_update_cmd_opens_the_page(clirunner, pages, args, page, message):
    result = clirunner.invoke(update_cmd.account_update_cmd, args)
    assert result.exit_code == 0, result.output
    assert [_page(url) for url in pages.opened] == [page]
    assert message in result.output
    # the username may have changed on the page
    assert pages.refreshed == [True]


def test_update_email_cmd_does_not_wait(clirunner, pages, monkeypatch):
    # the page doesn't redirect: the address changes with the emailed link
    def _no_wait(*_, **__):
        raise AssertionError("must not wait")

    monkeypatch.setattr(account_pages.AccountAction, "wait", _no_wait)
    # nobody listens: the browser doesn't come back
    monkeypatch.setattr(browser.click, "launch", pages.opened.append)
    closed = []
    close = account_pages.AccountAction.close
    monkeypatch.setattr(
        account_pages.AccountAction,
        "close",
        lambda self: (closed.append(1), close(self)),
    )
    deleted = []
    monkeypatch.setattr(
        AccountClient, "delete_local_state", lambda _self, key: deleted.append(key)
    )
    result = clirunner.invoke(update_cmd.account_update_cmd, ["--email"])
    assert result.exit_code == 0, result.output
    assert [_page(url) for url in pages.opened] == ["/v1/pages/update-email"]
    # the account service requires a loopback redirect_uri on this page
    query = _query(pages.opened[0])
    assert urlparse(query["redirect_uri"]).hostname == "127.0.0.1"
    assert query["redirect_uri"].startswith("http://127.0.0.1:")
    assert query["state"] and query["code_challenge"]
    assert closed == [1]
    assert (
        "Save the new address on the page, then open the link sent to it: "
        "the address changes when you open it." in result.output
    )
    assert "Waiting" not in result.output
    assert deleted == ["summary"]
    assert not pages.refreshed


@pytest.mark.parametrize("option", ["--username", "--firstname", "--current-password"])
def test_update_cmd_has_no_value_options(clirunner, pages, option):
    result = clirunner.invoke(update_cmd.account_update_cmd, [option, "x"])
    assert result.exit_code == 2
    assert not pages.opened


def test_password_cmd_opens_the_page(clirunner, pages):
    result = clirunner.invoke(password_cmd.account_password_cmd, [])
    assert result.exit_code == 0, result.output
    assert [_page(url) for url in pages.opened] == ["/v1/pages/update-password"]
    assert "Password successfully changed!" in result.output
    assert "Stopped waiting" not in result.output


def test_password_cmd_cancelled(clirunner, pages):
    pages.answer.update(kc_action_status="cancelled")
    result = clirunner.invoke(password_cmd.account_password_cmd, [])
    assert result.exit_code != 0
    assert str(result.exception) == "The change was cancelled."
    # nothing changed
    assert not pages.refreshed


def test_password_cmd_without_an_answer(clirunner, pages, monkeypatch):
    # e.g. the page was opened on another machine: it can't come back here
    monkeypatch.setattr(browser.click, "launch", pages.opened.append)
    monkeypatch.setattr(account_pages, "WAIT_SECONDS", 0)
    result = clirunner.invoke(password_cmd.account_password_cmd, [])
    assert result.exit_code == 0, result.output
    assert "successfully" not in result.output
    assert (
        "\nStopped waiting. If you finished on the page, the change is in effect."
        in result.output
    )
    assert pages.refreshed == [True]


def test_update_cmd_without_an_answer(clirunner, pages, monkeypatch):
    monkeypatch.setattr(browser.click, "launch", pages.opened.append)
    monkeypatch.setattr(account_pages, "WAIT_SECONDS", 0)
    result = clirunner.invoke(update_cmd.account_update_cmd, [])
    assert result.exit_code == 0, result.output
    assert "Profile successfully updated!" not in result.output
    assert (
        "\nStopped waiting. If you finished on the page, the change is in effect."
        in result.output
    )


def test_forgot_cmd_opens_the_page(clirunner, pages):
    result = clirunner.invoke(forgot_cmd.account_forgot_cmd, [])
    assert result.exit_code == 0, result.output
    assert pages.opened == [
        "https://api.accounts.piolabs.com/v1/pages/forgot-password"
        "?client_id=pio-user-api"
    ]
    result = clirunner.invoke(forgot_cmd.account_forgot_cmd, ["--username", "u"])
    assert result.exit_code == 2


def test_refresh_updates_the_cached_username(func_isolated_pio_core, monkeypatch):
    # pylint: disable=unused-argument
    app.set_state_item(
        "account",
        {
            "auth": {"access_token": "a"},
            "username": "old",
            "email": "old@example.com",
            "summary": {"profile": {"username": "old"}, "expire_at": 2**40},
        },
    )
    monkeypatch.setattr(
        AccountClient,
        "fetch_json_data",
        lambda *_, **__: {
            "profile": {"username": "new", "email": "new@example.com"},
            "user_id": "1",
        },
    )
    client = AccountClient()
    assert client.get_logged_username() == "old"
    assert client.get_logged_username(refresh=True) == "new"
    account = app.get_state_item("account")
    assert account["username"] == "new"
    assert account["email"] == "new@example.com"
    assert client.get_logged_username() == "new"


@pytest.mark.parametrize(
    "value, expected",
    [
        ("user@example.com", "user@example.com"),
        (" u.name ", "u.name"),
        ("org:team", "org:team"),
    ],
)
def test_access_accepts_account_usernames(value, expected):
    # PlatformIO Account's usernames don't all follow Core's own pattern
    assert validate_client(value) == expected


def test_access_refuses_an_empty_username():
    with pytest.raises(click.BadParameter):
        validate_client(" ")
