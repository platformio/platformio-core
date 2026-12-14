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

import json
import time
from datetime import datetime, timezone
from typing import List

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


def print_tokens(
    tokens: List[dict],
    json_output: bool,
    none_message: str,
    with_creator: bool = False,
) -> None:
    """Prints the tokens of `GET /v1/tokens`. ``with_creator`` adds who created
    each one, which an organization's `GET /v1/orgs/{orgname}/tokens` has"""
    if json_output:
        click.echo(json.dumps(tokens))
        return
    if not tokens:
        click.echo(none_message)
        return
    now = datetime.fromtimestamp(time.time(), timezone.utc)
    headers = ["ID", "Name", "Scopes", "Created", "Expires", "Last used"]
    if with_creator:
        headers.insert(4, "Created by")
    rows = []
    for token in tokens:
        row = [
            token["id"],
            token.get("name") or "",
            ", ".join(token.get("scopes") or []),
            _parse_time(token["created_at"]).strftime("%Y-%m-%d"),
            _expires(token, now),
            _last_used(token),
        ]
        if with_creator:
            # null once the creator's account is deleted
            row.insert(4, token.get("created_by") or "(deleted account)")
        rows.append(row)
    click.echo(tabulate(rows, headers=headers, tablefmt="plain"))


@click.command("list", short_help="List API tokens")
@click.option("--json-output", is_flag=True)
def token_list_cmd(json_output: bool):
    print_tokens(AccountClient().list_tokens(), json_output, "You have no API tokens")
