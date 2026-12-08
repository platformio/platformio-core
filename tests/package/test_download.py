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
from platformio.package import download
from platformio.package.download import FileDownloader
from platformio.package.exception import PackageDownloadStatusError
from platformio.registry import mirror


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


class _RecordingHandler(BaseHTTPRequestHandler):
    # the registry ("/download/...") redirects to the mirror on another host
    def do_GET(self):  # pylint: disable=invalid-name
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        if self.path.startswith("/download/"):
            self.send_response(302)
            self.send_header("Location", self.server.mirror_url)
            self.end_headers()
            return
        status = 403 if self.path.startswith("/expired") else 200
        self.send_response(status)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):  # pylint: disable=arguments-differ
        pass


@pytest.fixture
def registry_and_mirror(monkeypatch):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _RecordingHandler)
    httpd.seen = []
    # "localhost" and "127.0.0.1" are different hosts to requests
    httpd.mirror_url = "http://localhost:%d/t.tar.gz" % httpd.server_port
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    registry = "http://127.0.0.1:%d" % httpd.server_port
    monkeypatch.setattr(
        download, "is_registry_download_url", lambda url: url.startswith(registry)
    )
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: "tok")
    yield registry, httpd.seen
    httpd.shutdown()
    httpd.server_close()


def test_token_goes_to_registry_but_not_to_mirror(registry_and_mirror, tmp_path):
    registry, seen = registry_and_mirror
    fd = FileDownloader(registry + "/download/o/tool/t/1.0.0/t.tar.gz")
    fd.set_destination(str(tmp_path / "t.tar.gz"))
    fd.start(silent=True)

    assert seen == [
        ("/download/o/tool/t/1.0.0/t.tar.gz", "Bearer tok"),
        ("/t.tar.gz", None),
    ]


def test_no_token_to_other_hosts(registry_and_mirror, tmp_path):
    registry, seen = registry_and_mirror
    fd = FileDownloader(registry.replace("127.0.0.1", "localhost") + "/t.tar.gz")
    fd.set_destination(str(tmp_path / "t.tar.gz"))
    fd.start(silent=True)
    assert seen == [("/t.tar.gz", None)]


def test_status_error_carries_status_code(registry_and_mirror):
    registry, _ = registry_and_mirror
    with pytest.raises(PackageDownloadStatusError) as excinfo:
        FileDownloader(registry + "/expired/t.tar.gz")
    assert excinfo.value.status_code == 403
    assert str(excinfo.value).startswith("Got the unrecognized status code '403'")
