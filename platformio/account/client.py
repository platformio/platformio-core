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
import time
from typing import Callable, List, Optional
from urllib.parse import quote

from platformio import __accounts_api__, app
from platformio.exception import PlatformioException, UserSideException
from platformio.http import HTTPClient, HTTPClientError

# Seconds before the access token's expiry at which it is refreshed
ACCESS_TOKEN_EXPIRE_MARGIN = 60

# The device login's errors that end it (RFC 8628, 3.5)
DEVICE_LOGIN_ERRORS = {
    "access_denied": "Access was not approved in the browser. "
    "Run `pio account login` to try again.",
    "expired_token": "The login code has expired. "
    "Run `pio account login` to get a new one.",
}


# The browser confirmation's errors that end it (the same RFC 8628 errors)
CONFIRM_ERRORS = {
    "access_denied": "The change was not approved.",
    "expired_token": "The confirmation expired. Run the command again.",
}
# accounts' 403 when another account approved the confirmation
CONFIRMED_BY_ANOTHER_ACCOUNT = "Confirmed with another account"


# The scopes of an API token, in accounts' order
TOKEN_SCOPES = (
    "registry:read",
    "registry:publish",
    "registry:unpublish",
    "registry:access",
    "account:orgs",
)
# An organization's token can't manage organizations
ORG_TOKEN_SCOPES = tuple(scope for scope in TOKEN_SCOPES if scope != "account:orgs")
TOKEN_NAME_MAX_LENGTH = 100


class AccountError(PlatformioException):
    MESSAGE = "{0}"


class AccountNotAuthorized(AccountError, UserSideException):
    MESSAGE = "You are not authorized! Please log in to PlatformIO Account."


class AccountSessionExpired(AccountNotAuthorized):
    MESSAGE = (
        "Your PlatformIO Account session has expired. Please run `pio account login`."
    )


class AccountAlreadyAuthorized(AccountError, UserSideException):
    MESSAGE = "You are already authorized with {0} account."


class AccountConfirmationError(AccountError, UserSideException):
    """The browser confirmation ended without an approval: nothing changed"""


class AccountDeviceLoginEnded(AccountError, UserSideException):
    """The device login ended without an approval: it expired or was denied"""


class AccountChangeRefused(AccountError):
    """The server refused a change after its browser confirmation"""


class AccountServiceUnavailable(AccountError, UserSideException):
    MESSAGE = (
        "PlatformIO Account is temporarily unavailable, so the authorization "
        "could not be refreshed. You are still logged in; please try again later."
    )


class AccountClient(HTTPClient):  # pylint:disable=too-many-public-methods
    SUMMARY_CACHE_TTL = 60 * 60 * 24 * 7

    def __init__(self):
        super().__init__(__accounts_api__)

    @staticmethod
    def get_refresh_token():
        try:
            return app.get_state_item("account").get("auth").get("refresh_token")
        except Exception as exc:
            raise AccountNotAuthorized() from exc

    @staticmethod
    def save_local_session(data):
        # Count the access token's lifetime from the local clock: the server's
        # "access_token_expire" is wrong on a machine whose clock is off
        auth = data.get("auth") or {}
        expires_in = auth.get("expires_in")
        if isinstance(expires_in, int) and not isinstance(expires_in, bool):
            if expires_in > 0:
                auth["access_token_local_expire"] = int(time.time()) + expires_in
        app.set_state_item("account", data)

    @staticmethod
    def delete_local_session():
        app.delete_state_item("account")

    @staticmethod
    def delete_local_state(key):
        account = app.get_state_item("account")
        if not account or key not in account:
            return
        del account[key]
        app.set_state_item("account", account)

    def fetch_json_data(self, *args, **kwargs):
        try:
            return super().fetch_json_data(*args, **kwargs)
        except HTTPClientError as exc:
            raise AccountError(exc) from exc

    def fetch_authentication_token(self):
        if os.environ.get("PLATFORMIO_AUTH_TOKEN"):
            return os.environ.get("PLATFORMIO_AUTH_TOKEN")
        auth = app.get_state_item("account", {}).get("auth", {})
        expire = auth.get("access_token_local_expire") or auth.get(
            "access_token_expire"
        )
        if auth.get("access_token") and expire:
            # Refresh a minute early so the token doesn't expire in flight
            if expire - ACCESS_TOKEN_EXPIRE_MARGIN > time.time():
                return auth.get("access_token")
            if auth.get("refresh_token"):
                try:
                    data = super().fetch_json_data(
                        "post",
                        "/v1/login",
                        headers={
                            "Authorization": "Bearer %s" % auth.get("refresh_token")
                        },
                    )
                    self.save_local_session(data)
                    return data.get("auth").get("access_token")
                except HTTPClientError as exc:
                    # Only 401/403 mean the session is gone; a 5xx or a network
                    # error is transient, so keep the session for the next try
                    response = exc.response
                    if response is None or response.status_code not in (401, 403):
                        raise AccountServiceUnavailable() from exc
                    self.delete_local_session()
                    raise AccountSessionExpired() from exc
        raise AccountNotAuthorized()

    def login_with_code(self, client_id, code, redirect_uri, code_verifier=None):
        try:
            self.fetch_authentication_token()
        except:  # pylint:disable=bare-except
            pass
        else:
            raise AccountAlreadyAuthorized(
                app.get_state_item("account", {}).get("email", "")
            )

        data = {"client_id": client_id, "code": code, "redirect_uri": redirect_uri}
        if code_verifier is not None:
            data["code_verifier"] = code_verifier
        result = self.fetch_json_data("post", "/v1/login/code", data=data)
        self.save_local_session(result)
        return result

    def login_with_device(self, on_code: Callable[[dict], None]) -> dict:
        """Log in with the OAuth device flow (RFC 8628).

        ``on_code`` gets the server's device authorization (``user_code``,
        ``verification_uri``, ``verification_uri_complete``...) to show the user.
        It then polls until the user approves the login in a browser."""
        try:
            self.fetch_authentication_token()
        except:  # pylint:disable=bare-except
            pass
        else:
            raise AccountAlreadyAuthorized(
                app.get_state_item("account", {}).get("email", "")
            )

        try:
            device = super().fetch_json_data("post", "/v1/login/device")
        except HTTPClientError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 404:
                raise AccountError(
                    "Login in a browser is not available now. "
                    "Please try again later."
                ) from exc
            if status == 429:
                raise AccountError(
                    "Too many login attempts from your network. "
                    "Please try again in a minute."
                ) from exc
            raise AccountError(exc) from exc

        on_code(device)
        fetch = super().fetch_json_data  # HTTPClientError: the poll reads it
        try:
            data = self._poll_device(
                device,
                lambda device_code: fetch(
                    "post",
                    "/v1/login/device/token",
                    data={"device_code": device_code},
                ),
                DEVICE_LOGIN_ERRORS,
                AccountDeviceLoginEnded,
            )
        except HTTPClientError as exc:
            raise AccountError(exc) from exc
        self.save_local_session(data)
        return data

    def confirm_change(
        self, on_code: Callable[[dict], None], send_change: Callable[[str], dict]
    ) -> dict:
        """Confirm a change to the account in a browser, instead of a password.

        ``on_code`` gets the device authorization to show, as in
        ``login_with_device``. ``send_change(device_code)`` sends the change; it
        is repeated every ``interval`` seconds while the server answers that the
        approval is pending, which changes nothing. The device code is
        single-use, so an approval applies the change once."""
        try:
            device = super().fetch_json_data(
                "post", "/v1/confirm", x_with_authorization=True
            )
        except HTTPClientError as exc:
            raise AccountError(exc) from exc

        on_code(device)
        try:
            return self._poll_device(
                device, send_change, CONFIRM_ERRORS, AccountConfirmationError
            )
        except HTTPClientError as exc:
            response = exc.response
            if (
                response is not None
                and response.status_code == 403
                and exc.message == CONFIRMED_BY_ANOTHER_ACCOUNT
            ):
                raise AccountConfirmationError(
                    "Approved with another account. Approve as %s, the account "
                    "you're logged in with." % self.get_logged_username()
                ) from exc
            raise AccountChangeRefused(exc) from exc

    def _poll_device(self, device, request, errors, error_class):
        """Calls ``request(device_code)`` every ``interval`` seconds until the
        device authorization is approved (RFC 8628, 3.4-3.5). Raises
        ``error_class`` with a message from ``errors`` for an error that ends
        it, and lets any other HTTPClientError through."""
        interval = device.get("interval") or 5
        deadline = time.monotonic() + device["expires_in"]
        while True:
            time.sleep(interval)
            if time.monotonic() > deadline:
                raise error_class(errors["expired_token"])
            try:
                return request(device["device_code"])
            except HTTPClientError as exc:
                error = self._device_login_error(exc)
                if error == "authorization_pending":
                    continue
                if error == "slow_down":
                    interval += 5  # RFC 8628, 3.5
                    continue
                if error in errors:
                    raise error_class(errors[error]) from exc
                raise

    @staticmethod
    def _device_login_error(exc: HTTPClientError) -> Optional[str]:
        if exc.response is None or exc.response.status_code != 400:
            return None
        try:
            return exc.response.json().get("error")
        except ValueError:
            return None

    def logout(self):
        refresh_token = self.get_refresh_token()
        self.delete_local_session()
        try:
            self.fetch_json_data(
                "post",
                "/v1/logout",
                data={"refresh_token": refresh_token},
            )
        except AccountError:
            pass
        return True

    @staticmethod
    def _tokens_path(orgname: Optional[str] = None) -> str:
        if orgname is None:
            return "/v1/tokens"
        return "/v1/orgs/%s/tokens" % quote(orgname, safe="")

    def create_token(
        self,
        on_code: Callable[[dict], None],
        name: str,
        scopes: List[str],
        expires_in_days: int,
        orgname: Optional[str] = None,
    ) -> str:
        """Create an API token once the user confirms it in a browser. With
        ``orgname``, the organization owns the token."""
        path = "/v1/token" if orgname is None else self._tokens_path(orgname)
        fetch = super().fetch_json_data  # HTTPClientError: the poll reads it
        result = self.confirm_change(
            on_code,
            lambda device_code: fetch(
                "post",
                path,
                data={
                    "device_code": device_code,
                    "name": name,
                    "scopes": " ".join(scopes),
                    "expires_in_days": expires_in_days,
                },
                x_with_authorization=True,
            ),
        )
        return result["auth_token"]

    def list_tokens(self, orgname: Optional[str] = None) -> List[dict]:
        return self.fetch_json_data(
            "get", self._tokens_path(orgname), x_with_authorization=True
        )

    def revoke_token(self, token_id: str, orgname: Optional[str] = None) -> dict:
        return self.fetch_json_data(
            "delete",
            "%s/%s" % (self._tokens_path(orgname), quote(token_id, safe="")),
            x_with_authorization=True,
        )

    def revoke_tokens(self, orgname: Optional[str] = None) -> dict:
        return self.fetch_json_data(
            "delete", self._tokens_path(orgname), x_with_authorization=True
        )

    def get_account_info(self, offline=False, refresh=False):
        """The account's summary, cached for a week. ``refresh`` fetches it
        anew: a username or email changed on PlatformIO Account's pages
        doesn't end the session, so the cache can be out of date."""
        account = app.get_state_item("account") or {}
        if (
            not refresh
            and account.get("summary")
            and account["summary"].get("expire_at", 0) > time.time()
        ):
            return account["summary"]
        if offline and account.get("email"):
            return {
                "profile": {
                    "email": account.get("email"),
                    "username": account.get("username"),
                }
            }
        result = self.fetch_json_data(
            "get",
            "/v1/summary",
            x_with_authorization=True,
        )
        account["summary"] = dict(
            profile=result.get("profile"),
            packages=result.get("packages"),
            subscriptions=result.get("subscriptions"),
            user_id=result.get("user_id"),
            expire_at=int(time.time()) + self.SUMMARY_CACHE_TTL,
        )
        # the session's own copy, shown when offline
        for key in ("username", "email"):
            if key in account and (result.get("profile") or {}).get(key):
                account[key] = result["profile"][key]
        app.set_state_item("account", account)
        return result

    def get_logged_username(self, refresh=False):
        return (
            self.get_account_info(offline=not refresh, refresh=refresh)
            .get("profile")
            .get("username")
        )

    def destroy_account(self, on_code: Callable[[dict], None]) -> dict:
        """Delete the account once the user confirms it in a browser"""
        fetch = super().fetch_json_data  # HTTPClientError: the poll reads it
        return self.confirm_change(
            on_code,
            lambda device_code: fetch(
                "delete",
                "/v1/account",
                data={"device_code": device_code},
                x_with_authorization=True,
            ),
        )

    def create_org(self, orgname, email, displayname):
        return self.fetch_json_data(
            "post",
            "/v1/orgs",
            data={"orgname": orgname, "email": email, "displayname": displayname},
            x_with_authorization=True,
        )

    def get_org(self, orgname):
        return self.fetch_json_data(
            "get",
            "/v1/orgs/%s" % orgname,
            x_with_authorization=True,
        )

    def list_orgs(self):
        return self.fetch_json_data(
            "get",
            "/v1/orgs",
            x_with_authorization=True,
        )

    def update_org(self, orgname, data):
        return self.fetch_json_data(
            "put",
            "/v1/orgs/%s" % orgname,
            data={k: v for k, v in data.items() if v},
            x_with_authorization=True,
        )

    def destroy_org(self, orgname):
        return self.fetch_json_data(
            "delete",
            "/v1/orgs/%s" % orgname,
            x_with_authorization=True,
        )

    def add_org_owner(self, orgname, username):
        return self.fetch_json_data(
            "post",
            "/v1/orgs/%s/owners" % orgname,
            data={"username": username},
            x_with_authorization=True,
        )

    def list_org_owners(self, orgname):
        return self.fetch_json_data(
            "get",
            "/v1/orgs/%s/owners" % orgname,
            x_with_authorization=True,
        )

    def remove_org_owner(self, orgname, username):
        return self.fetch_json_data(
            "delete",
            "/v1/orgs/%s/owners" % orgname,
            params={"username": username},
            x_with_authorization=True,
        )

    def create_team(self, orgname, teamname, description):
        return self.fetch_json_data(
            "post",
            "/v1/orgs/%s/teams" % orgname,
            data={"name": teamname, "description": description},
            x_with_authorization=True,
        )

    def destroy_team(self, orgname, teamname):
        return self.fetch_json_data(
            "delete",
            "/v1/orgs/%s/teams/%s" % (orgname, teamname),
            x_with_authorization=True,
        )

    def get_team(self, orgname, teamname):
        return self.fetch_json_data(
            "get",
            "/v1/orgs/%s/teams/%s" % (orgname, teamname),
            x_with_authorization=True,
        )

    def list_teams(self, orgname):
        return self.fetch_json_data(
            "get",
            "/v1/orgs/%s/teams" % orgname,
            x_with_authorization=True,
        )

    def update_team(self, orgname, teamname, data):
        return self.fetch_json_data(
            "put",
            "/v1/orgs/%s/teams/%s" % (orgname, teamname),
            data={k: v for k, v in data.items() if v},
            x_with_authorization=True,
        )

    def add_team_member(self, orgname, teamname, username):
        return self.fetch_json_data(
            "post",
            "/v1/orgs/%s/teams/%s/members" % (orgname, teamname),
            data={"username": username},
            x_with_authorization=True,
        )

    def remove_team_member(self, orgname, teamname, username):
        return self.fetch_json_data(
            "delete",
            "/v1/orgs/%s/teams/%s/members" % (orgname, teamname),
            params={"username": username},
            x_with_authorization=True,
        )
