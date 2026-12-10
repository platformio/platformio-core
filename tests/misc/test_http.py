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

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from platformio import http


class _Handler(BaseHTTPRequestHandler):
    # answers with the statuses in `server.statuses`, one per request; the last repeats
    def _answer(self):
        server = self.server
        server.hits.append(self.command)
        status = server.statuses[min(len(server.hits), len(server.statuses)) - 1]
        body = b'{"message": "status %d"}' % status
        self.send_response(status)
        if status == 429:
            self.send_header("Retry-After", "3600")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = _answer

    def log_message(self, *args):  # pylint: disable=arguments-differ
        pass


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.hits = []
    httpd.statuses = [200]
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def sleeps(monkeypatch):
    # record the back-off instead of sleeping; urllib3 calls `time.sleep`
    calls = []
    monkeypatch.setattr(time, "sleep", calls.append)
    return calls


@pytest.fixture
def client(server, monkeypatch):
    monkeypatch.setattr(http, "ensure_internet_on", lambda **_: True)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return http.HTTPClient("http://127.0.0.1:%d" % server.server_port)


def test_requests_are_not_throttled(client, server, sleeps):
    for _ in range(3):
        assert client.send_request("get", "/").status_code == 200
    assert server.hits == ["GET"] * 3
    assert sleeps == []


@pytest.mark.parametrize("method", ["get", "head"])
def test_retry_safe_methods_on_server_error(client, server, sleeps, method):
    server.statuses = [503, 502, 200]
    assert client.send_request(method, "/").status_code == 200
    assert server.hits == [method.upper()] * 3
    # the first retry is immediate (urllib3); then 2 s, with up to 1 s of jitter
    assert len(sleeps) == 1 and 2 <= sleeps[0] <= 3


def test_retry_gives_up_after_three_retries(client, server, sleeps):
    server.statuses = [503]
    with pytest.raises(http.HTTPClientError):
        client.send_request("get", "/")
    assert server.hits == ["GET"] * 4
    assert len(sleeps) == 2 and 2 <= sleeps[0] <= 3 and 4 <= sleeps[1] <= 5


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_no_retry_for_unsafe_methods(client, server, sleeps, method):
    server.statuses = [503, 200]
    assert client.send_request(method, "/").status_code == 503
    assert server.hits == [method.upper()]
    assert sleeps == []


@pytest.mark.parametrize("method", ["get", "head"])
def test_no_retry_on_too_many_requests(client, server, sleeps, method):
    # the registry's 429 is a download ban of hours: don't wait for "Retry-After"
    server.statuses = [429, 200]
    response = client.send_request(method, "/")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3600"
    assert server.hits == [method.upper()]
    assert sleeps == []
