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

from typing import Optional

import click

from platformio.account.client import AccountClient


@click.command("revoke", short_help="Revoke an API token")
@click.argument("token_id", metavar="<id>", required=False)
@click.option("--all", "revoke_all", is_flag=True, help="Revoke every API token")
def token_revoke_cmd(token_id: Optional[str], revoke_all: bool):
    if bool(token_id) == revoke_all:
        raise click.UsageError("Give a token <id> or --all, not both or neither.")
    client = AccountClient()
    if revoke_all:
        click.confirm(
            "Revoke every API token of your account? "
            "Whatever uses one of them stops working.",
            abort=True,
        )
        result = client.revoke_tokens()
        click.secho("%d API tokens revoked." % result["revoked"], fg="green")
        return
    client.revoke_token(token_id)
    click.secho("API token %s revoked." % token_id, fg="green")
