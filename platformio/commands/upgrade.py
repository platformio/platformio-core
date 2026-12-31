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
import os
import re
import subprocess

import click

from platformio import VERSION, __version__, app, exception, fs
from platformio.compat import is_proxy_set
from platformio.http import fetch_remote_content
from platformio.package.manager.core import update_core_packages
from platformio.proc import get_pythonexe_path

PYPI_JSON_URL = "https://pypi.org/pypi/platformio/json"
DEVELOP_ZIP_URL = "https://github.com/platformio/platformio-core/archive/develop.zip"
DEVELOP_INIT_SCRIPT_URL = (
    "https://raw.githubusercontent.com/platformio/platformio-core"
    "/develop/platformio/__init__.py"
)


class HomebrewManagedError(exception.UserSideException):
    MESSAGE = (
        "This PlatformIO Core is installed and managed by Homebrew. "
        "Please use the following command instead:\n{0}"
    )


@click.command("upgrade", short_help="Upgrade PlatformIO Core to the latest version")
@click.option("--dev", is_flag=True, help="Use development branch")
@click.option(
    "--stable",
    is_flag=True,
    help="Use the latest stable release, even if a development version is installed",
)
@click.option("--verbose", "-v", is_flag=True)
def cli(dev, stable, verbose):
    if dev and stable:
        raise click.UsageError("Options `--dev` and `--stable` are mutually exclusive")

    update_core_packages()

    latest_version = None if dev else get_latest_version(stable)
    if __version__ == latest_version:
        return click.secho(
            "You're up-to-date!\nPlatformIO %s is currently the "
            "newest version available." % __version__,
            fg="green",
        )

    to_develop = dev or (is_develop_version() and not stable)
    if is_homebrew_install():
        raise HomebrewManagedError(get_homebrew_upgrade_command(to_develop))

    click.secho("Please wait while upgrading PlatformIO Core ...", fg="yellow")

    python_exe = get_pythonexe_path()
    pkg_spec = "platformio"
    if to_develop:
        pkg_spec = DEVELOP_ZIP_URL
    elif stable:
        # pip replaces a newer development version only with an exact version
        pkg_spec = f"platformio=={latest_version}"

    try:
        # PIO Core and its PyPI dependencies
        subprocess.run(
            get_pip_install_args(python_exe, pkg_spec),
            check=True,
            stdout=subprocess.PIPE if not verbose else None,
        )

        # Check version
        output = subprocess.run(
            [python_exe, "-m", "platformio", "--version"],
            check=True,
            stdout=subprocess.PIPE,
        ).stdout.decode()
        assert "version" in output
        actual_version = output.split("version", 1)[1].strip()
        click.secho(
            "PlatformIO has been successfully upgraded to %s" % actual_version,
            fg="green",
        )
        click.echo("Release notes: ", nl=False)
        click.secho("https://docs.piolabs.com/resources/changelog", fg="cyan")
        if app.get_session_var("caller_id"):
            click.secho(
                "Warning! Please restart IDE to affect PIO Home changes", fg="yellow"
            )
    except (AssertionError, subprocess.CalledProcessError) as exc:
        click.secho(
            "\nWarning!!! Could not automatically upgrade the PlatformIO Core.",
            fg="red",
        )
        click.secho(
            "Please upgrade it manually using the following command:\n",
            fg="red",
        )
        click.secho(f'"{python_exe}" -m pip install -U {pkg_spec}\n', fg="cyan")
        raise exception.ReturnErrorCode(1) from exc

    return True


def get_pip_install_args(python_exe, pkg_spec):
    # "eager" also upgrades the dependencies to the latest allowed versions
    args = [
        python_exe,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--upgrade-strategy",
        "eager",
        pkg_spec,
    ]
    if is_proxy_set(socks=True):
        args.append("requests[socks]")
    return args


def is_develop_version():
    return not all(c.isdigit() for c in __version__ if c != ".")


def is_homebrew_install():
    return os.path.join("Cellar", "platformio") in fs.get_source_dir()


def get_homebrew_upgrade_command(to_develop):
    if to_develop != is_develop_version():
        # `brew upgrade` does not switch between the stable and HEAD versions
        return "brew uninstall platformio && brew install %splatformio" % (
            "--HEAD " if to_develop else ""
        )
    if to_develop:
        return "brew upgrade --fetch-HEAD platformio"
    return "brew update && brew upgrade platformio"


def get_latest_version(stable=False):
    try:
        if not stable and not str(VERSION[2]).isdigit():
            try:
                return get_develop_latest_version()
            except:  # pylint: disable=bare-except
                pass
        return get_pypi_latest_version()
    except Exception as exc:
        raise exception.GetLatestVersionError() from exc


def get_develop_latest_version():
    version = None
    content = fetch_remote_content(DEVELOP_INIT_SCRIPT_URL)
    for line in content.split("\n"):
        line = line.strip()
        if not line.startswith("VERSION"):
            continue
        match = re.match(r"VERSION\s*=\s*\(([^\)]+)\)", line)
        if not match:
            continue
        version = match.group(1)
        for c in (" ", "'", '"'):
            version = version.replace(c, "")
        version = ".".join(version.split(","))
    assert version
    return version


def get_pypi_latest_version():
    content = fetch_remote_content(PYPI_JSON_URL)
    return json.loads(content)["info"]["version"]
