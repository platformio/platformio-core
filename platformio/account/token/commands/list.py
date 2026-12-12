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
import time
from datetime import datetime, timezone

import click
from tabulate import tabulate

from platformio.account.client import AccountClient


def _parse_time(value: str) -> datetime:
    # accounts' format: YYYY-MM-DDTHH:MM:SSZ, UTC
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _expires(token: dict, now: datetime) -> str:
    expires_at = _parse_time(token["expires_at"])
    return "expired" if expires_at <= now else expires_at.strftime("%Y-%m-%d")


def _last_used(token: dict) -> str:
    if not token.get("last_used_at"):
        return "never"
    result = _parse_time(token["last_used_at"]).strftime("%Y-%m-%d")
    if token.get("last_used_client"):
        result += " (%s)" % token["last_used_client"]
    return result


@click.command("list", short_help="List API tokens")
@click.option("--json-output", is_flag=True)
def token_list_cmd(json_output: bool):
    tokens = AccountClient().list_tokens()
    if json_output:
        return click.echo(json.dumps(tokens))
    if not tokens:
        return click.echo("You have no API tokens")
    now = datetime.fromtimestamp(time.time(), timezone.utc)
    rows = [
        (
            token["id"],
            token.get("name") or "",
            ", ".join(token.get("scopes") or []),
            _parse_time(token["created_at"]).strftime("%Y-%m-%d"),
            _expires(token, now),
            _last_used(token),
        )
        for token in tokens
    ]
    return click.echo(
        tabulate(
            rows,
            headers=("ID", "Name", "Scopes", "Created", "Expires", "Last used"),
            tablefmt="plain",
        )
    )
