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

import json
import math
from typing import Optional
from urllib.parse import urlparse

from platformio import __registry_mirror_hosts__
from platformio.cache import ContentCache
from platformio.exception import UserSideException
from platformio.http import HTTPClient
from platformio.registry.client import RegistryClient


class RegistryFileMirrorIterator:
    HTTP_CLIENT_INSTANCES = {}

    def __init__(self, download_url):
        self.download_url = download_url
        self._url_parts = urlparse(download_url)
        self._mirror = "%s://%s" % (self._url_parts.scheme, self._url_parts.netloc)
        self._visited_mirrors = []

    def __iter__(self):  # pylint: disable=non-iterator-returned
        return self

    def __next__(self):
        cache_key = ContentCache.key_from_args(
            "head", self.download_url, self._visited_mirrors
        )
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
            response = http.send_request(
                "get",
                self._url_parts.path,
                allow_redirects=False,
                stream=True,
                params=(
                    dict(bypass=",".join(self._visited_mirrors))
                    if self._visited_mirrors
                    else None
                ),
                x_with_authorization=RegistryClient.allowed_private_packages(),
            )
            try:
                if response.status_code not in (302, 307):
                    # after a bypass, 404 means every mirror has been tried
                    if response.status_code == 404 and self._visited_mirrors:
                        raise StopIteration
                    raise UserSideException(self._error_message(response))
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
                "1h",
            )
            return (
                response.headers.get("Location"),
                response.headers.get("X-PIO-Content-SHA256"),
            )

    def _error_message(self, response) -> str:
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
                self._url_parts.netloc,
            )
        wait = humanize_retry_after(response.headers.get("Retry-After"))
        if wait:
            message = "%s\nTry again in ~%s." % (message, wait)
        return message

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
