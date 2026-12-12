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

"""Account changes on PlatformIO Account's own sign-in pages.

A change such as a new password is one page of the account service
(``/v1/pages/<action>``): an authorization request that sends the browser
back to a listener on this machine (RFC 8252) once the user is done. The
authorization code it brings is not needed and is dropped."""

import base64
import hashlib
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlencode, urlparse

from platformio import __accounts_api__
from platformio.account.client import AccountError
from platformio.exception import UserSideException

CLIENT_ID = "pio-user-api"
# How long to wait for the browser to come back
WAIT_SECONDS = 10 * 60

DONE_PAGE = (
    b"<!doctype html><meta charset='utf-8'><title>PlatformIO Account</title>"
    b"<p>Done. You can close this page and return to the terminal.</p>"
)


class AccountActionError(AccountError, UserSideException):
    pass


def page_url(action: str, **params: str) -> str:
    """The account service's page for ``action``, such as "update-password";
    it sends the browser on to the sign-in service"""
    query = dict(client_id=CLIENT_ID, **params)
    return "%s/v1/pages/%s?%s" % (__accounts_api__, action, urlencode(query))


class AccountAction:
    """One page's change with a loopback listener on a free port"""

    def __init__(self, action: str):
        self.action = action
        self.state = secrets.token_urlsafe(32)
        self.result: Optional[dict] = None
        self._server = HTTPServer(("127.0.0.1", 0), self._make_handler())
        self._server.timeout = 1

    @property
    def redirect_uri(self) -> str:
        return "http://127.0.0.1:%d/" % self._server.server_address[1]

    def url(self) -> str:
        verifier = secrets.token_urlsafe(32)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        return page_url(
            self.action,
            redirect_uri=self.redirect_uri,
            response_type="code",
            scope="openid",
            state=self.state,
            code_challenge=challenge,
            code_challenge_method="S256",
        )

    def wait(self, seconds: Optional[float] = None) -> Optional[dict]:
        """The redirect's query once the browser comes back with this
        action's ``state``; None after ``seconds`` (WAIT_SECONDS) or on
        Ctrl+C"""
        if seconds is None:
            seconds = WAIT_SECONDS
        deadline = time.monotonic() + seconds
        try:
            while self.result is None and time.monotonic() < deadline:
                self._server.handle_request()
        except KeyboardInterrupt:
            pass
        finally:
            self.close()
        return self.result

    def close(self) -> None:
        self._server.server_close()

    def _make_handler(self):
        action = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # pylint: disable=invalid-name
                query = {
                    key: values[0]
                    for key, values in parse_qs(urlparse(self.path).query).items()
                }
                # anything else (a favicon, another page) is not the answer
                if not secrets.compare_digest(query.get("state", ""), action.state):
                    self.send_error(404)
                    return
                action.result = query
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(DONE_PAGE)

            def log_message(self, *args):  # pylint: disable=arguments-differ
                pass

        return Handler


def check_result(result: Optional[dict]) -> bool:
    """True when the page reported the change done; False when it isn't
    known (the browser didn't come back). Raises for a cancelled or failed
    change."""
    if result is None:
        return False
    status = result.get("kc_action_status")
    if status == "cancelled" or result.get("error") == "access_denied":
        raise AccountActionError("The change was cancelled.")
    if status == "error" or result.get("error"):
        raise AccountActionError(
            "The change failed: %s"
            % (result.get("error_description") or result.get("error") or status)
        )
    return True
