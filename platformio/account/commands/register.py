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

from platformio.account.browser import device_code_prompt, refuse_in_ci_for_token
from platformio.account.client import AccountClient, AccountDeviceLoginEnded


@click.command("register", short_help="Create new PlatformIO Account")
def account_register_cmd():
    # The account is created on PlatformIO Account's login page
    refuse_in_ci_for_token("register")
    try:
        AccountClient().login_with_device(
            device_code_prompt(
                "To create an account",
                hint="Choose Register on the page. You set your password after "
                "confirming your email: open the email's link in this same browser.",
            )
        )
    except AccountDeviceLoginEnded as exc:
        raise AccountDeviceLoginEnded(
            "%s\nIf you finished registering in another browser or on another "
            "device, run `pio account login`." % exc
        ) from exc
    click.secho("Successfully logged in!", fg="green")
