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

import json
import math
import time
from typing import Callable, Dict, Optional
from urllib.parse import parse_qs, urlparse

import requests

from platformio import __registry_mirror_hosts__, app
from platformio.account.client import AccountClient, AccountError
from platformio.cache import ContentCache
from platformio.exception import UserSideException
from platformio.http import CLIENT_ID_HEADER, HTTPClient, HTTPClientError

# a signed mirror link is cached until it expires, less this margin
SIGNED_LINK_MARGIN = 300
UNSIGNED_LINK_CACHE_VALID = "1h"

# the former hosts: projects may still pin packages by their download URLs
FORMER_DOWNLOAD_HOSTS = [
    "dl.registry.platformio.org",
    "dl.registry.nm1.platformio.org",
]


class RegistryDownloadLimitError(UserSideException):
    """The registry refused a download for a limit (429): the command stops."""


class RegistryFileMirrorIterator:
    HTTP_CLIENT_INSTANCES = {}

    def __init__(self, download_url):
        self.download_url = download_url
        self._url_parts = urlparse(download_url)
        self._mirror = "%s://%s" % (self._url_parts.scheme, self._url_parts.netloc)
        self._visited_mirrors = []
        self._renewed = False

    def __iter__(self):  # pylint: disable=non-iterator-returned
        return self

    def _cache_key(self) -> str:
        return ContentCache.key_from_args(
            "head", self.download_url, self._visited_mirrors
        )

    def renew(self) -> bool:
        """Ask the registry again for the mirror that refused the last link.

        A mirror answers 403 to a signed link that has expired. Done once:
        drop the cached lookup and forget the mirror, so the next lookup
        does not bypass it. Returns False when already done.
        """
        if self._renewed or not self._visited_mirrors:
            return False
        self._renewed = True
        self._visited_mirrors.pop()
        with ContentCache("http") as cc:
            cc.delete(self._cache_key())
        return True

    def __next__(self):
        cache_key = self._cache_key()
        with ContentCache("http") as cc:
            result = cc.get(cache_key)
            if result is not None:
                try:
                    headers = json.loads(result)
                    mirror = headers.get("X-PIO-Mirror")
                    # Only use the cached entry if it identifies a mirror we
                    # have not already tried. Without this, a cached redirect
                    # to a failing mirror would be returned forever because
                    # _visited_mirrors never advances on the cache-hit path.
                    if mirror and mirror not in self._visited_mirrors:
                        self._visited_mirrors.append(mirror)
                        return (
                            headers["Location"],
                            headers["X-PIO-Content-SHA256"],
                        )
                except (ValueError, KeyError):
                    pass

            http = self.get_http_client()
            # GET, not HEAD: only GET carries the registry's error message in
            # the body; stream=True so an unexpected 200 never pulls the file
            params = (
                dict(bypass=",".join(self._visited_mirrors))
                if self._visited_mirrors
                else None
            )
            response = send_with_registry_token(
                lambda headers: http.send_request(
                    "get",
                    self._url_parts.path,
                    allow_redirects=False,
                    stream=True,
                    params=params,
                    headers=headers,
                )
            )
            try:
                if response.status_code not in (302, 307):
                    # after a bypass, 404 means every mirror has been tried
                    if response.status_code == 404 and self._visited_mirrors:
                        raise StopIteration
                    raise registry_refusal(response, self._url_parts.netloc)
            finally:
                response.close()
            stop_conditions = [
                not response.headers.get("Location"),
                not response.headers.get("X-PIO-Mirror"),
                response.headers.get("X-PIO-Mirror") in self._visited_mirrors,
            ]
            if any(stop_conditions):
                raise StopIteration
            self._visited_mirrors.append(response.headers.get("X-PIO-Mirror"))
            cache_valid = link_cache_valid(response.headers.get("Location"))
            if cache_valid:
                cc.set(
                    cache_key,
                    json.dumps(
                        {
                            "Location": response.headers.get("Location"),
                            "X-PIO-Content-SHA256": response.headers.get(
                                "X-PIO-Content-SHA256"
                            ),
                            "X-PIO-Mirror": response.headers.get("X-PIO-Mirror"),
                        }
                    ),
                    cache_valid,
                )
            return (
                response.headers.get("Location"),
                response.headers.get("X-PIO-Content-SHA256"),
            )

    def get_http_client(self):
        if self._mirror not in RegistryFileMirrorIterator.HTTP_CLIENT_INSTANCES:
            endpoints = [self._mirror]
            for host in __registry_mirror_hosts__:
                endpoint = f"https://dl.{host}"
                if endpoint not in endpoints:
                    endpoints.append(endpoint)
            RegistryFileMirrorIterator.HTTP_CLIENT_INSTANCES[self._mirror] = HTTPClient(
                endpoints
            )
        return RegistryFileMirrorIterator.HTTP_CLIENT_INSTANCES[self._mirror]


def registry_refusal(response: requests.Response, host: str) -> UserSideException:
    """The error for a download the registry refused, with its own message."""
    try:
        message = response.json()["message"]
    except (KeyError, TypeError, ValueError):
        message = None
    if not message and response.status_code == 429:
        message = (
            "Download limit exceeded. Try again later. "
            "If this persists, contact contact@piolabs.com"
        )
    elif not message:
        message = "Got the unexpected status code %d from %s" % (
            response.status_code,
            host,
        )
    wait = humanize_retry_after(response.headers.get("Retry-After"))
    if wait:
        message = "%s\nTry again in ~%s." % (message, wait)
    if response.status_code == 429:
        return RegistryDownloadLimitError(message)
    return UserSideException(message)


def link_cache_valid(location: str) -> Optional[str]:
    """How long to cache a mirror link: a signed one until it expires."""
    expires = parse_qs(urlparse(location).query).get("expires")
    if not expires:
        return UNSIGNED_LINK_CACHE_VALID
    try:
        seconds = int(expires[0]) - int(time.time()) - SIGNED_LINK_MARGIN
    except ValueError:
        return UNSIGNED_LINK_CACHE_VALID
    return "%ds" % seconds if seconds > 0 else None


def is_registry_download_url(url: str) -> bool:
    parts = urlparse(url)
    hosts = ["dl.%s" % host for host in __registry_mirror_hosts__]
    return (
        parts.scheme == "https"
        and parts.path.startswith("/download/")
        and parts.netloc in hosts + FORMER_DOWNLOAD_HOSTS
    )


def fetch_registry_token() -> Optional[str]:
    """The account's token, or None: a download works without one."""
    try:
        return AccountClient().fetch_authentication_token()
    except AccountError:
        return None


def get_client_id_headers() -> Dict[str, str]:
    if not app.get_setting("enable_telemetry"):
        return {}
    return {CLIENT_ID_HEADER: app.get_cid()}


def send_with_registry_token(
    send: Callable[[Dict[str, str]], requests.Response],
) -> requests.Response:
    """Send a registry download request with the account's token, if any.

    The registry counts downloads per account. When it can't take the token
    (400: refused; 503 behind retries: the account service is down), the
    request is repeated once without it, as an anonymous download.
    """
    base_headers = get_client_id_headers()
    token = fetch_registry_token()
    if not token:
        return send(dict(base_headers))
    try:
        response = send({**base_headers, "Authorization": "Bearer %s" % token})
    except (requests.exceptions.RetryError, HTTPClientError) as exc:
        cause = (
            exc if isinstance(exc, requests.exceptions.RetryError) else exc.__cause__
        )
        if not isinstance(cause, requests.exceptions.RetryError):
            raise
        return send(dict(base_headers))
    if response.status_code not in (400, 503):
        return response
    response.close()
    return send(dict(base_headers))


def humanize_retry_after(value: Optional[str]) -> Optional[str]:
    """Turn a Retry-After in seconds into a rounded-up wait, e.g. "5 minutes".

    The HTTP-date form and malformed values give None: the hint is dropped.
    """
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    for unit, size in (("hour", 3600), ("minute", 60)):
        if seconds >= size:
            count = math.ceil(seconds / size)
            break
    else:
        unit, count = "second", seconds
    return "%d %s%s" % (count, unit, "" if count == 1 else "s")
