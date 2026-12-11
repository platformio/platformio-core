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

import click

from platformio.account.browser import open_account_page, refuse_in_ci_for_token


@click.command("update", short_help="Update profile information")
@click.option(
    "--email", is_flag=True, help="Change the email address instead of the profile"
)
def account_update_cmd(email):
    refuse_in_ci_for_token("update")
    if email:
        if open_account_page("UPDATE_EMAIL", "To change your email address"):
            click.secho(
                "If asked, confirm the new address with the link sent to it.",
                fg="green",
            )
        return
    if open_account_page(
        "UPDATE_PROFILE", "To change your username, first or last name"
    ):
        click.secho("Profile successfully updated!", fg="green")
