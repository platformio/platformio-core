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

# pylint: disable=unused-argument,protected-access

import socket
import sys

import pytest
import requests

from platformio import __check_internet_hosts__, app, http, proc
from platformio.registry.client import RegistryClient


def test_platformio_cli():
    result = proc.exec_command(["pio", "--help"])
    assert result["returncode"] == 0
    # pylint: disable=unsupported-membership-test
    assert "Usage: pio [OPTIONS] COMMAND [ARGS]..." in result["out"]


@pytest.mark.registry
def test_ping_internet_ips():
    for host in __check_internet_hosts__:
        requests.get("http://%s" % host, allow_redirects=False, timeout=2)


def test_api_internet_offline(without_internet, isolated_pio_core):
    regclient = RegistryClient()
    with pytest.raises(http.InternetConnectionError):
        regclient.fetch_json_data("get", "/v3/search")


@pytest.fixture
def fresh_internet_check():
    # `_internet_on` is memoized for 10 s; don't let other tests see the patched result
    http._internet_on.reset()  # pylint: disable=no-member
    yield
    http._internet_on.reset()  # pylint: disable=no-member


@pytest.mark.usefixtures("fresh_internet_check")
def test_internet_check_reports_offline(monkeypatch):
    # every host fails over TCP and over the HTTPS fallback (issue #4980)
    def _fail_connect(*args, **kwargs):
        raise OSError("Network is unreachable")

    def _fail_request(*args, **kwargs):
        raise requests.exceptions.ConnectionError("Network is unreachable")

    monkeypatch.setattr(http.socket, "create_connection", _fail_connect)
    monkeypatch.setattr(http.requests, "get", _fail_request)
    assert http._internet_on() is False
    with pytest.raises(http.InternetConnectionError):
        http.ensure_internet_on(raise_exception=True)


@pytest.mark.usefixtures("fresh_internet_check")
def test_internet_check_keeps_default_socket_timeout(monkeypatch):
    timeouts = []

    def _connect(address, timeout=None, **kwargs):
        timeouts.append(timeout)
        return socket.socket()

    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(var, raising=False)
        monkeypatch.delenv(var.lower(), raising=False)
    monkeypatch.setattr(http.socket, "create_connection", _connect)
    default_timeout = socket.getdefaulttimeout()
    assert http._internet_on() is True
    assert socket.getdefaulttimeout() == default_timeout
    assert timeouts and timeouts[0] is not None


def test_api_all_endpoints_fail(monkeypatch):
    # the error names the cause and the host instead of an empty message
    def _fail_request(session, method, url, *args, **kwargs):
        raise requests.exceptions.ConnectionError(
            "Connection refused by %s" % session._x_base_url
        )

    monkeypatch.setattr(http, "ensure_internet_on", lambda **kwargs: True)
    monkeypatch.setattr(http.HTTPSession, "request", _fail_request)
    client = http.HTTPClient(
        ["https://first.example.com", "https://second.example.com"]
    )
    with pytest.raises(http.HTTPClientError) as exc_info:
        client.send_request("get", "/v3/search")
    assert str(exc_info.value) == (
        "Could not connect to second.example.com: "
        "Connection refused by https://second.example.com"
    )
    assert exc_info.value.response is None
    assert isinstance(exc_info.value.__cause__, requests.exceptions.ConnectionError)


@pytest.mark.registry
def test_api_cache(monkeypatch, isolated_pio_core):
    regclient = RegistryClient()
    api_kwargs = {"method": "get", "path": "/v3/search", "x_cache_valid": "10s"}
    result = regclient.fetch_json_data(**api_kwargs)
    assert result and "total" in result
    monkeypatch.setattr(http, "_internet_on", lambda: False)
    assert regclient.fetch_json_data(**api_kwargs) == result


def test_telemetry_disabled():
    # the suite must not report usage to the production collector,
    # neither from the test process nor from the `pio` processes it spawns
    assert app.get_setting("enable_telemetry") is False
    result = proc.exec_command(
        [
            sys.executable,
            "-c",
            "from platformio import app; print(app.get_setting('enable_telemetry'))",
        ]
    )
    assert result["out"].strip() == "False", result
