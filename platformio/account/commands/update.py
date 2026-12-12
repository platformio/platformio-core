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

import click

from platformio.account.browser import (
    open_account_page,
    refuse_in_ci_for_token,
    show_page,
)
from platformio.account.client import AccountClient
from platformio.account.pages import AccountAction


@click.command("update", short_help="Update profile information")
@click.option(
    "--email", is_flag=True, help="Change the email address instead of the profile"
)
def account_update_cmd(email):
    refuse_in_ci_for_token("update")
    if email:
        # With Verify Email on, the page doesn't redirect after Save: the
        # address changes when the emailed link is opened, so don't wait.
        # The page still needs a loopback redirect_uri to open.
        action = AccountAction("update-email")
        try:
            show_page("To change your email address", action.url())
        finally:
            action.close()
        click.echo("")
        click.echo(
            "Save the new address on the page, then open the link sent to it: "
            "the address changes when you open it."
        )
        AccountClient().delete_local_state("summary")
        return
    if open_account_page(
        "update-profile", "To change your username, first or last name"
    ):
        click.secho("Profile successfully updated!", fg="green")
