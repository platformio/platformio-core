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

import os
import sys

import click

from platformio.account.client import AccountClient


@click.command("login", short_help="Log in to PlatformIO Account")
@click.option("-u", "--username", help="Log in with a username or email")
@click.option("-p", "--password", help="The password for --username")
def account_login_cmd(username, password):
    client = AccountClient()
    if username is None and password is None and has_terminal():
        client.login_with_device(show_device_code)
    else:
        if username is None:
            username = click.prompt("Username or email")
        if password is None:
            password = click.prompt("Password", hide_input=True)
        client.login(username, password)
    click.secho("Successfully logged in!", fg="green")


def show_device_code(device):
    url = device.get("verification_uri_complete") or device["verification_uri"]
    click.echo("To log in, open this page in your browser:")
    click.echo("")
    click.secho("    %s" % url, fg="cyan")
    click.echo("")
    click.echo(
        "Check that it shows the code %s, log in, and approve access."
        % click.style(device["user_code"], bold=True)
    )
    if can_open_browser():
        click.launch(url)
    click.echo("Waiting for the approval... (press Ctrl+C to cancel)")


def has_terminal():
    # Without a terminal (CI, piped input) nobody can approve the login in a
    # browser, so the username and password are read from the input there
    return sys.stdin.isatty()


def can_open_browser():
    # Over SSH or without a display, a browser would open on the wrong
    # machine or as a text browser in this terminal
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        return False
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True
