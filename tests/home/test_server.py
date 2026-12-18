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

import asyncio
import os

import pytest

from platformio.home import cli as home_cli
from platformio.home import run as home_run
from platformio.home.rpc.handlers.piocore import PIOCoreRPC
from platformio.home.run import RequestGuardMiddleware


def call_guard(bind_host, scope_type, path="/", query=b"", **headers):
    """Pass one request through the guard; return the app's scope or the refusal"""
    reached = []
    sent = []

    async def app(scope, *_):
        reached.append(scope)

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": scope_type,
        "path": path,
        "query_string": query,
        "headers": [
            (name.replace("_", "-").encode(), value.encode())
            for name, value in headers.items()
        ],
    }
    asyncio.run(RequestGuardMiddleware(app, host=bind_host)(scope, receive, send))
    return reached, sent


def assert_refused(result, scope_type):
    reached, sent = result
    assert not reached
    if scope_type == "websocket":
        assert sent == [{"type": "websocket.close", "code": 1008, "reason": ""}]
    else:
        assert sent[0]["status"] == 403


@pytest.fixture
def shutdowns(monkeypatch):
    calls = []

    async def fake_shutdown_server(_=None):
        calls.append(True)

    monkeypatch.setattr(home_run, "shutdown_server", fake_shutdown_server)
    return calls


@pytest.mark.parametrize("host", ["127.0.0.1:8008", "localhost:8008", "[::1]:8008"])
def test_guard_accepts_websocket_from_own_page(host):
    reached, _ = call_guard(
        "127.0.0.1", "websocket", host=host, origin="http://" + host
    )
    assert reached


def test_guard_accepts_websocket_without_origin():
    # non-browser clients, such as the IDE, send no Origin
    reached, _ = call_guard("127.0.0.1", "websocket", host="127.0.0.1:8008")
    assert reached


@pytest.mark.parametrize(
    "origin", ["https://evil.example", "http://127.0.0.1:3000", "null"]
)
def test_guard_refuses_websocket_from_another_page(origin):
    assert_refused(
        call_guard("127.0.0.1", "websocket", host="127.0.0.1:8008", origin=origin),
        "websocket",
    )


@pytest.mark.parametrize("scope_type", ["http", "websocket"])
def test_guard_refuses_unknown_host_on_loopback(scope_type):
    # DNS rebinding: another site's name resolves to 127.0.0.1
    assert_refused(
        call_guard(
            "127.0.0.1",
            scope_type,
            host="evil.example:8008",
            origin="http://evil.example:8008",
        ),
        scope_type,
    )


def test_guard_any_host_when_open_for_inbound_connections():
    reached, _ = call_guard(
        "0.0.0.0",
        "websocket",
        host="192.168.1.10:8008",
        origin="http://192.168.1.10:8008",
    )
    assert reached
    assert_refused(
        call_guard(
            "0.0.0.0",
            "websocket",
            host="192.168.1.10:8008",
            origin="https://evil.example",
        ),
        "websocket",
    )


def test_guard_allows_page_navigation_from_another_site():
    reached, _ = call_guard(
        "127.0.0.1",
        "http",
        path="/session/abc/",
        host="127.0.0.1:8008",
        sec_fetch_site="cross-site",
    )
    assert reached


def test_guard_shutdown_by_ide(shutdowns):
    # the IDE stops servers of other windows without their session id
    reached, _ = call_guard(
        "127.0.0.1", "http", query=b"__shutdown__=1", host="127.0.0.1:45000"
    )
    assert reached and shutdowns


@pytest.mark.parametrize(
    "path,query,headers",
    [
        ("/x", b"__shutdown__", {"sec_fetch_site": "cross-site"}),
        ("/x", b"__shutdown__", {"sec_fetch_site": "same-site"}),
        ("/session/abc/__shutdown__", b"", {"origin": "https://evil.example"}),
    ],
)
def test_guard_refuses_shutdown_from_another_page(shutdowns, path, query, headers):
    assert_refused(
        call_guard(
            "127.0.0.1",
            "http",
            path=path,
            query=query,
            host="127.0.0.1:8008",
            **headers,
        ),
        "http",
    )
    assert not shutdowns


@pytest.fixture
def started(monkeypatch):
    calls = {}

    def fake_run_server(**kwargs):
        calls.update(kwargs)
        calls["session_env"] = os.environ.get("PLATFORMIO_HOME_SESSION_ID")

    monkeypatch.setattr(home_cli, "run_server", fake_run_server)
    monkeypatch.setattr(home_cli, "is_port_used", lambda *_: False)
    monkeypatch.delenv("PLATFORMIO_HOME_SESSION_ID", raising=False)
    return calls


def test_home_session_id_from_environment(clirunner, validate_cliresult, started):
    result = clirunner.invoke(
        home_cli.cli,
        ["--no-open"],
        env={"PLATFORMIO_HOME_SESSION_ID": "s3cr3t"},
    )
    validate_cliresult(result)
    assert started["home_url"] == "http://127.0.0.1:8008/session/s3cr3t/"
    # not inherited by the programs PIO Home starts
    assert started["session_env"] is None


def test_home_session_id_option(clirunner, validate_cliresult, started):
    result = clirunner.invoke(home_cli.cli, ["--no-open", "--session-id", "abc"])
    validate_cliresult(result)
    assert started["home_url"] == "http://127.0.0.1:8008/session/abc/"


def test_home_random_session_id_by_default(clirunner, validate_cliresult, started):
    urls = []
    for _ in range(2):
        validate_cliresult(clirunner.invoke(home_cli.cli, ["--no-open"]))
        urls.append(started["home_url"])
    prefix = "http://127.0.0.1:8008/session/"
    assert all(url.startswith(prefix) and url.endswith("/") for url in urls)
    assert len(urls[0]) == len(prefix) + 32 + 1
    assert urls[0] != urls[1]


def test_home_already_started_with_random_session(clirunner, monkeypatch):
    launched = []
    monkeypatch.setattr(home_cli, "is_port_used", lambda *_: True)
    monkeypatch.setattr(home_cli.click, "launch", launched.append)
    monkeypatch.delenv("PLATFORMIO_HOME_SESSION_ID", raising=False)
    result = clirunner.invoke(home_cli.cli, [])
    assert result.exit_code == 0
    assert "already started" in result.output
    # its session id is unknown here: a URL with another one would be refused
    assert not launched
    clirunner.invoke(home_cli.cli, ["--session-id", "abc"])
    assert launched == ["http://127.0.0.1:8008/session/abc/"]


def test_core_exec_takes_only_cwd_from_spawn(monkeypatch, tmp_path):
    spawned = {}

    class FakeTransport:
        @staticmethod
        def close():
            pass

        @staticmethod
        def get_returncode():
            return 0

    async def fake_subprocess_exec(_, protocol_factory, *args, **kwargs):
        spawned.update(args=args, kwargs=kwargs)
        protocol = protocol_factory()
        protocol.process_exited()
        return FakeTransport(), protocol

    monkeypatch.setattr(asyncio.BaseEventLoop, "subprocess_exec", fake_subprocess_exec)
    result = asyncio.run(
        PIOCoreRPC().exec(
            ["--version"],
            {
                "spawn": {
                    "cwd": str(tmp_path),
                    "executable": "/bin/sh",
                    "env": {"PYTHONPATH": str(tmp_path)},
                }
            },
        )
    )
    assert result["returncode"] == 0
    assert spawned["kwargs"] == {"stdin": None, "cwd": str(tmp_path)}
    assert spawned["args"][-1] == "--version"
