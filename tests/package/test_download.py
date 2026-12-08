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
import requests

from platformio import http
from platformio.package.download import FileDownloader


class _StallingHandler(BaseHTTPRequestHandler):
    # promises a body, sends a part of it and then stops sending
    def do_GET(self):  # pylint: disable=invalid-name
        self.send_response(200)
        self.send_header("Content-Length", "1024")
        self.end_headers()
        self.wfile.write(b"x" * 16)
        self.wfile.flush()
        self.server.release.wait(10)

    def log_message(self, *args):  # pylint: disable=arguments-differ
        pass


@pytest.fixture
def stalling_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _StallingHandler)
    httpd.daemon_threads = True
    httpd.release = threading.Event()
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d/package.tar.gz" % httpd.server_port
    httpd.release.set()
    httpd.shutdown()
    httpd.server_close()


def test_default_timeout_has_read_limit():
    assert http.__default_requests_timeout__ == (10, 60)


def test_stalled_download_fails(stalling_server, tmp_path, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(http, "__default_requests_timeout__", (10, 0.5))
    downloader = FileDownloader(stalling_server, str(tmp_path))
    started = time.time()
    with pytest.raises(requests.exceptions.ConnectionError):
        downloader.start(with_progress=False, silent=True)
    assert time.time() - started < 5
