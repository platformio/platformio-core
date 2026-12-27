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

"""What `pio account` commands show to send the user to a web browser"""

import os
import sys
from typing import Callable, Optional

import click

from platformio.account import pages
from platformio.account.client import AccountClient, AccountError
from platformio.exception import UserSideException
from platformio.proc import is_ci


class BrowserRequiredInCI(AccountError, UserSideException):
    pass


def refuse_in_ci(message: str) -> None:
    # Nobody is there to approve in a browser: fail at once instead of
    # waiting until the code expires
    if is_ci():
        raise BrowserRequiredInCI(message)


def refuse_in_ci_for_token(command: str) -> None:
    refuse_in_ci(
        "`pio account %s` needs a web browser, so it doesn't run in CI. "
        "Use the PLATFORMIO_AUTH_TOKEN environment variable there." % command
    )


def device_code_prompt(
    intro: str, hint: Optional[str] = None
) -> Callable[[dict], None]:
    """Shows a device authorization (RFC 8628) to approve in a browser.
    ``intro`` starts the first line and says what is approved, such as
    "To log in"."""

    def _show(device: dict) -> None:
        # Not `verification_uri_complete`: Keycloak's approval page shows neither
        # the code nor the change, so with the code in the link anyone's link
        # could be approved. Typing the code from this terminal ties the approval
        # to this command (RFC 8628, 5.4).
        url = device["verification_uri"]
        click.echo(
            "%s, open this page in your browser and enter the code %s:"
            % (intro, click.style(device["user_code"], bold=True)),
        )
        click.echo("")
        click.secho("    %s" % url, fg="cyan")
        click.echo("")
        click.echo("Then log in if asked and approve.")
        if hint:
            click.echo(hint)
        # Ask first: a browser opened at once would cover the code the page
        # asks for. Without a terminal to answer, open nothing rather than
        # wait for a key that never comes.
        if can_open_browser() and stdin_is_terminal():
            click.prompt(
                "Press Enter to open the page in your browser (or Ctrl+C to cancel)...",
                default="",
                show_default=False,
                prompt_suffix="",
            )
            click.launch(url)
        click.echo("Waiting for the approval... (press Ctrl+C to cancel)")

    return _show


def show_page(intro: str, url: str) -> None:
    click.echo("%s, open this page in your browser:" % intro)
    click.echo("")
    click.secho("    %s" % url, fg="cyan")
    if can_open_browser():
        click.launch(url)


def open_account_page(action: str, intro: str) -> bool:
    """Opens PlatformIO Account's page for one change and waits until the
    browser comes back. True when the page reported the change done, False
    when Core didn't hear back (the change may still be done there)."""
    action = pages.AccountAction(action)
    show_page(intro, action.url())
    click.echo("")
    if not can_open_browser():
        click.echo(
            "If you open it on another machine, it can't come back here when "
            "you're done, but the change still takes effect."
        )
    click.echo("Waiting until you're done on the page... (press Ctrl+C to stop)")
    done = pages.check_result(action.wait())
    if not done:
        # Ctrl+C or timeout: the cursor may be mid-line after ^C
        click.echo("")
        click.echo(
            "Stopped waiting. If you finished on the page, the change is in effect."
        )
    # the username or email may have changed there
    client = AccountClient()
    try:
        client.get_account_info(refresh=True)
    except AccountError:
        # not logged in, or offline: at least don't show the old one
        client.delete_local_state("summary")
    return done


def stdin_is_terminal() -> bool:
    return sys.stdin.isatty()


def can_open_browser() -> bool:
    # Over SSH or without a display, a browser would open on the wrong
    # machine or as a text browser in this terminal
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        return False
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True
