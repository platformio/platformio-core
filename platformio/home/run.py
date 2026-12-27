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

import asyncio
import os
from contextlib import asynccontextmanager
from urllib.parse import urlparse, urlsplit

import click
import uvicorn
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.status import HTTP_403_FORBIDDEN, WS_1008_POLICY_VIOLATION
from starlette.websockets import WebSocketClose

from platformio.exception import PlatformioException
from platformio.home.rpc.handlers.account import AccountRPC
from platformio.home.rpc.handlers.app import AppRPC
from platformio.home.rpc.handlers.ide import IDERPC
from platformio.home.rpc.handlers.misc import MiscRPC
from platformio.home.rpc.handlers.os import OSRPC
from platformio.home.rpc.handlers.piocore import PIOCoreRPC
from platformio.home.rpc.handlers.platform import PlatformRPC
from platformio.home.rpc.handlers.project import ProjectRPC
from platformio.home.rpc.handlers.registry import RegistryRPC
from platformio.home.rpc.server import WebSocketJSONRPCServerFactory
from platformio.package.manager.core import get_core_package_dir
from platformio.proc import force_exit

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


class RequestGuardMiddleware:
    """Refuse requests that a web page of another site sends through the browser.

    The browser lets any page open a WebSocket to PIO Home or send it a request.
    The RPC reads and writes files and runs programs, so only PIO Home's own page
    may use it, and only PIO Home's own page or a non-browser client, such as
    the IDE, may shut the server down.
    """

    def __init__(self, app, host):
        self.app = app
        # a server bound to loopback answers only to loopback names,
        # which keeps out a DNS rebinding of another site's name to 127.0.0.1
        self.loopback_only = host in LOOPBACK_HOSTS

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        if not self.is_allowed(scope):
            if scope["type"] == "websocket":
                return await WebSocketClose(code=WS_1008_POLICY_VIOLATION)(
                    scope, receive, send
                )
            return await PlainTextResponse("Forbidden", status_code=HTTP_403_FORBIDDEN)(
                scope, receive, send
            )
        if scope["type"] == "http" and b"__shutdown__" in scope.get(
            "query_string", b""
        ):
            await shutdown_server()
        return await self.app(scope, receive, send)

    def is_allowed(self, scope):
        headers = Headers(scope=scope)
        host = headers.get("host", "").lower()
        if self.loopback_only and urlsplit("//" + host).hostname not in LOOPBACK_HOSTS:
            return False
        if scope["type"] == "http" and not self.is_shutdown_request(scope):
            return True
        # a browser always sends Origin with a WebSocket, and current browsers
        # send Sec-Fetch-Site with any request; the IDE's client sends neither
        origin = headers.get("origin")
        if origin is not None and urlsplit(origin).netloc.lower() != host:
            return False
        return headers.get("sec-fetch-site", "none") in ("none", "same-origin")

    @staticmethod
    def is_shutdown_request(scope):
        return b"__shutdown__" in scope.get("query_string", b"") or scope.get(
            "path", ""
        ).endswith("/__shutdown__")


async def shutdown_server(_=None):
    asyncio.get_running_loop().call_later(0.5, force_exit)
    return PlainTextResponse("Server has been shutdown!")


async def protected_page(_):
    return PlainTextResponse(
        "Protected PlatformIO Home session", status_code=HTTP_403_FORBIDDEN
    )


def run_server(host, port, no_open, shutdown_timeout, home_url):
    contrib_dir = get_core_package_dir("contrib-piohome")
    if not os.path.isdir(contrib_dir):
        raise PlatformioException("Invalid path to PIO Home Contrib")

    ws_rpc_factory = WebSocketJSONRPCServerFactory(shutdown_timeout)
    ws_rpc_factory.add_object_handler(AccountRPC(), namespace="account")
    ws_rpc_factory.add_object_handler(AppRPC(), namespace="app")
    ws_rpc_factory.add_object_handler(IDERPC(), namespace="ide")
    ws_rpc_factory.add_object_handler(MiscRPC(), namespace="misc")
    ws_rpc_factory.add_object_handler(OSRPC(), namespace="os")
    ws_rpc_factory.add_object_handler(PIOCoreRPC(), namespace="core")
    ws_rpc_factory.add_object_handler(ProjectRPC(), namespace="project")
    ws_rpc_factory.add_object_handler(PlatformRPC(), namespace="platform")
    ws_rpc_factory.add_object_handler(RegistryRPC(), namespace="registry")

    path = urlparse(home_url).path
    routes = [
        WebSocketRoute(path + "wsrpc", ws_rpc_factory, name="wsrpc"),
        Route(path + "__shutdown__", shutdown_server, methods=["POST"]),
        Mount(path, StaticFiles(directory=contrib_dir, html=True), name="static"),
    ]
    if path != "/":
        routes.append(Route("/", protected_page))

    @asynccontextmanager
    async def app_lifespan(_):
        click.echo("PIO Home has been started. Press Ctrl+C to shutdown.")
        if not no_open:
            click.launch(home_url)
        yield

    uvicorn.run(
        Starlette(
            middleware=[Middleware(RequestGuardMiddleware, host=host)],
            routes=routes,
            lifespan=app_lifespan,
        ),
        host=host,
        port=port,
        log_level="warning",
    )
