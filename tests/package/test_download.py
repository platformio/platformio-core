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
import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from platformio import http
from platformio.__main__ import main as pio_main
from platformio.package import download
from platformio.package.download import FileDownloader
from platformio.package.exception import PackageDownloadStatusError, PackageException
from platformio.package.manager import _download
from platformio.package.manager.tool import ToolPackageManager
from platformio.registry import mirror
from platformio.registry.mirror import RegistryDownloadLimitError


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


@pytest.fixture
def refused_url():
    # a port nobody listens on: bind one, then close it
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return "http://127.0.0.1:%d/package.tar.gz" % port


@pytest.mark.usefixtures("func_isolated_pio_core")
@pytest.mark.parametrize("server", ["refused_url", "stalling_server"])
def test_network_error_is_user_side(server, request, tmp_path, monkeypatch, capsys):
    # a network failure is not a bug in Core: no traceback, no "report this problem"
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(http, "__default_requests_timeout__", (10, 0.5))
    url = request.getfixturevalue(server)
    tm = ToolPackageManager()
    tm.set_log_level(logging.ERROR)
    with pytest.raises(PackageException) as excinfo:
        tm.download(url)
    assert str(excinfo.value).startswith("Could not download %s: " % url)
    assert isinstance(excinfo.value.__cause__, requests.exceptions.RequestException)
    assert not list((tmp_path / "downloads").iterdir())
    assert "bit.ly" not in capsys.readouterr().out


@pytest.mark.usefixtures("func_isolated_pio_core")
def test_failed_download_without_progressbar_is_not_cached(
    stalling_server, tmp_path, monkeypatch
):
    # quiet output with no progress bar (e.g. "pio pkg install -s" in CI) must
    # not keep a partial file as if the download had succeeded
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("PLATFORMIO_DISABLE_PROGRESSBAR", "true")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(http, "__default_requests_timeout__", (10, 0.5))
    tm = ToolPackageManager()
    tm.set_log_level(logging.WARNING)
    with pytest.raises(PackageException):
        tm.download(stalling_server)
    assert not list((tmp_path / "downloads").iterdir())


LIMIT_MESSAGE = (
    "Download limit reached. See "
    "https://docs.piolabs.com/get-started/platformio-account"
)


class _RecordingHandler(BaseHTTPRequestHandler):
    # the registry ("/download/...") redirects to the mirror on another host
    def do_GET(self):  # pylint: disable=invalid-name
        self.server.seen.append(
            (
                self.path,
                self.headers.get("Authorization"),
                self.headers.get("X-PIO-Client-ID"),
            )
        )
        if self.path.startswith("/download/"):
            self.send_response(302)
            self.send_header("Location", self.server.mirror_url)
            self.end_headers()
            return
        if self.path.startswith("/limited"):
            body = json.dumps({"message": LIMIT_MESSAGE}).encode()
            self.send_response(429)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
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
    monkeypatch.setenv("PLATFORMIO_SETTING_ENABLE_TELEMETRY", "yes")
    monkeypatch.setattr(mirror.app, "get_cid", lambda: "cid-1")
    yield registry, httpd.seen
    httpd.shutdown()
    httpd.server_close()


def test_token_and_client_id_go_to_registry_but_not_to_mirror(
    registry_and_mirror, tmp_path
):
    registry, seen = registry_and_mirror
    fd = FileDownloader(registry + "/download/o/tool/t/1.0.0/t.tar.gz")
    fd.set_destination(str(tmp_path / "t.tar.gz"))
    fd.start(silent=True)

    assert seen == [
        ("/download/o/tool/t/1.0.0/t.tar.gz", "Bearer tok", "cid-1"),
        ("/t.tar.gz", None, None),
    ]


def test_no_token_to_other_hosts(registry_and_mirror, tmp_path):
    registry, seen = registry_and_mirror
    fd = FileDownloader(registry.replace("127.0.0.1", "localhost") + "/t.tar.gz")
    fd.set_destination(str(tmp_path / "t.tar.gz"))
    fd.start(silent=True)
    assert seen == [("/t.tar.gz", None, None)]


def test_status_error_carries_status_code(registry_and_mirror):
    registry, _ = registry_and_mirror
    with pytest.raises(PackageDownloadStatusError) as excinfo:
        FileDownloader(registry + "/expired/t.tar.gz")
    assert excinfo.value.status_code == 403
    assert str(excinfo.value).startswith("Got the unrecognized status code '403'")


def test_registry_download_limit_shows_registry_message(registry_and_mirror):
    registry, seen = registry_and_mirror
    with pytest.raises(RegistryDownloadLimitError) as excinfo:
        FileDownloader(registry + "/limited/t.tar.gz")
    assert str(excinfo.value) == LIMIT_MESSAGE
    # one request: no retry, no anonymous repeat
    assert len(seen) == 1


@pytest.mark.usefixtures("func_isolated_pio_core")
def test_registry_download_limit_stops_pkg_install(
    registry_and_mirror, tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("PLATFORMIO_SETTING_ENABLE_TELEMETRY", "no")
    registry, seen = registry_and_mirror
    argv = ["pio", "pkg", "install", "--global"]
    for path in ("/limited/t.tar.gz", "/t.tar.gz"):
        argv += ["-l", registry + path]
    assert pio_main(argv) != 0
    assert LIMIT_MESSAGE in capsys.readouterr().err
    # the second package is not tried
    assert [item[0] for item in seen] == ["/limited/t.tar.gz"]


@pytest.mark.usefixtures("func_isolated_pio_core")
def test_retry_without_progressbar_succeeds(tmp_path, monkeypatch):
    # the progress bar fails on some terminals: a good retry without it wins
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path))
    monkeypatch.delenv("PLATFORMIO_DISABLE_PROGRESSBAR", raising=False)

    class _Downloader:
        def __init__(self, _url):
            self.dest = None

        def set_destination(self, dest):
            self.dest = dest

        def start(self, with_progress=True, **_):
            if with_progress:
                raise IOError("terminal")
            with open(self.dest, "wb") as fp:
                fp.write(b"ok")

    monkeypatch.setattr(_download, "FileDownloader", _Downloader)
    tm = ToolPackageManager()
    tm.set_log_level(logging.INFO)
    with open(tm.download("http://127.0.0.1/t.tar.gz"), "rb") as fp:
        assert fp.read() == b"ok"
