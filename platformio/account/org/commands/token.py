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

from typing import Optional, Tuple

import click

from platformio.account.client import ORG_TOKEN_SCOPES, AccountClient
from platformio.account.token.commands.create import (
    create_token,
    token_create_options,
)
from platformio.account.token.commands.list import print_tokens
from platformio.account.token.commands.revoke import revoke_tokens


@click.command("create", short_help="Create an API token of an organization")
@click.argument("orgname")
@token_create_options(ORG_TOKEN_SCOPES)
def org_token_create_cmd(
    orgname: str,
    name: Optional[str],
    scopes: Tuple[str, ...],
    expires_in_days: int,
):
    create_token(
        "org token create",
        "To create an API token for the organization %s" % orgname,
        name,
        scopes,
        expires_in_days,
        orgname=orgname,
    )


@click.command("list", short_help="List API tokens of an organization")
@click.argument("orgname")
@click.option("--json-output", is_flag=True)
def org_token_list_cmd(orgname: str, json_output: bool):
    print_tokens(
        AccountClient().list_tokens(orgname=orgname),
        json_output,
        "The organization %s has no API tokens" % orgname,
        with_creator=True,
    )


@click.command("revoke", short_help="Revoke an API token of an organization")
@click.argument("orgname")
@click.argument("token_id", metavar="<id>", required=False)
@click.option(
    "--all",
    "revoke_all",
    is_flag=True,
    help="Revoke every API token of the organization",
)
def org_token_revoke_cmd(orgname: str, token_id: Optional[str], revoke_all: bool):
    revoke_tokens(token_id, revoke_all, orgname=orgname)


@click.group(
    "token",
    commands=[
        org_token_create_cmd,
        org_token_list_cmd,
        org_token_revoke_cmd,
    ],
    short_help="Manage API tokens of an organization",
)
def org_token_cmd():
    pass
