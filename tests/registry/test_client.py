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

import requests

from platformio import http
from platformio.account.client import AccountClient
from platformio.registry.client import RegistryClient


class _Response:
    status_code = 200

    @staticmethod
    def json():
        return {}


def _capture_timeouts(monkeypatch):
    timeouts = []

    def request(_session, _method, _url, *_args, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        return _Response()

    monkeypatch.setattr(requests.Session, "request", request)
    monkeypatch.setattr(http, "ensure_internet_on", lambda **_: True)
    # a write clears the HTTP cache; keep it away from the real cache dir
    monkeypatch.setattr(http, "cleanup_content_cache", lambda _namespace: None)
    monkeypatch.setattr(
        AccountClient, "fetch_authentication_token", lambda _self: "token"
    )
    return timeouts


def test_publish_has_no_read_timeout(monkeypatch, tmp_path):
    timeouts = _capture_timeouts(monkeypatch)
    archive = tmp_path / "package.tar.gz"
    archive.write_bytes(b"archive")
    RegistryClient().publish_package("owner", "library", str(archive))
    assert timeouts == [(10, None)]


def test_api_requests_have_read_timeout(monkeypatch):
    timeouts = _capture_timeouts(monkeypatch)
    RegistryClient().fetch_json_data("get", "/v3/search")
    RegistryClient().unpublish_package("owner", "library", "name")
    assert timeouts == [(10, 60), (10, 60)]
