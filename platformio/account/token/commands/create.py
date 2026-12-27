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

import time
from typing import Optional, Tuple

import click

from platformio.account.browser import device_code_prompt, refuse_in_ci
from platformio.account.client import (
    TOKEN_NAME_MAX_LENGTH,
    TOKEN_SCOPES,
    AccountClient,
)

DEFAULT_SCOPE = "registry:read"
MAX_EXPIRES_IN_DAYS = 365


def token_create_options(scopes: Tuple[str, ...]):
    """The options of `pio account token create` and `pio org token create`"""

    def decorator(f):
        f = click.option(
            "--expires-in-days",
            type=click.IntRange(1, MAX_EXPIRES_IN_DAYS),
            default=MAX_EXPIRES_IN_DAYS,
            show_default=True,
        )(f)
        f = click.option(
            "--scope",
            "scopes",
            multiple=True,
            type=click.Choice(scopes),
            default=(DEFAULT_SCOPE,),
            show_default=True,
            help="What the token may do, repeat it for several scopes. Without "
            'registry:read, private packages look "not found" to the token',
        )(f)
        return click.option(
            "--name", help="What the token is for (up to 100 characters)"
        )(f)

    return decorator


def create_token(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    command: str,
    intro: str,
    name: Optional[str],
    scopes: Tuple[str, ...],
    expires_in_days: int,
    orgname: Optional[str] = None,
) -> None:
    """Creates an API token after a browser confirmation and prints it.
    ``intro`` starts the confirmation prompt and names what the token is for:
    Keycloak's approval page doesn't say what is approved."""
    # API tokens can't create tokens, so PLATFORMIO_AUTH_TOKEN is no way out
    refuse_in_ci(
        "`pio %s` needs a web browser, so it doesn't run in CI. "
        "Run it in a terminal." % command
    )
    if name is None:
        name = click.prompt("Token name")
    name = name.strip()
    if not name or len(name) > TOKEN_NAME_MAX_LENGTH:
        raise click.BadParameter(
            "it must be 1-%d characters long" % TOKEN_NAME_MAX_LENGTH,
            param_hint="--name",
        )
    scopes = tuple(scope for scope in TOKEN_SCOPES if scope in scopes)
    expires_at = time.time() + expires_in_days * 24 * 60 * 60
    if "registry:read" not in scopes:
        click.secho(
            "Warning! Without the registry:read scope, private packages look "
            '"not found" to this token.',
            fg="yellow",
            err=True,
        )
    auth_token = AccountClient().create_token(
        device_code_prompt(intro),
        name,
        list(scopes),
        expires_in_days,
        orgname=orgname,
    )
    click.secho("API token created:", fg="green")
    click.echo("")
    click.echo(auth_token)
    click.echo("")
    click.echo("It is shown only now: store it safely.")
    click.echo("Scopes: %s" % ", ".join(scopes))
    click.echo("Expires: %s (UTC)" % time.strftime("%Y-%m-%d", time.gmtime(expires_at)))


@click.command("create", short_help="Create an API token")
@token_create_options(TOKEN_SCOPES)
def token_create_cmd(
    name: Optional[str],
    scopes: Tuple[str, ...],
    expires_in_days: int,
):
    create_token(
        "account token create",
        "To create an API token",
        name,
        scopes,
        expires_in_days,
    )
