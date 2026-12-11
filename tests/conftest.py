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

import functools
import os

import pytest
from click.testing import CliRunner

from platformio import http
from platformio.package.meta import PackageSpec, PackageType
from platformio.registry.client import RegistryClient


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: installs toolchains or frameworks, or builds for an embedded "
        "board; deselect with '-m \"not integration\"'",
    )
    config.addinivalue_line(
        "markers", "registry: talks to the live PlatformIO Registry"
    )
    # keep test runs out of usage statistics; the environment variable also
    # reaches the `pio` processes that tests spawn
    os.environ["PLATFORMIO_SETTING_ENABLE_TELEMETRY"] = "No"


@pytest.fixture(scope="session")
def validate_cliresult():
    def decorator(result):
        assert result.exit_code == 0, "{} => {}".format(result.exception, result.output)
        assert not result.exception, "{} => {}".format(result.exception, result.output)

    return decorator


@pytest.fixture(scope="session")
def clirunner(request, tmpdir_factory):
    cache_dir = tmpdir_factory.mktemp(".cache")
    backup_env_vars = {
        "PLATFORMIO_CACHE_DIR": {"new": str(cache_dir)},
        "PLATFORMIO_WORKSPACE_DIR": {"new": None},
    }
    for key, item in backup_env_vars.items():
        # pylint: disable=unnecessary-dict-index-lookup
        backup_env_vars[key]["old"] = os.environ.get(key)
        if item["new"] is not None:
            os.environ[key] = item["new"]
        elif key in os.environ:
            del os.environ[key]

    def fin():
        for key, item in backup_env_vars.items():
            if item["old"] is not None:
                os.environ[key] = item["old"]
            elif key in os.environ:
                del os.environ[key]

    request.addfinalizer(fin)

    return CliRunner()


def _isolated_pio_core(request, tmpdir_factory):
    core_dir = tmpdir_factory.mktemp(".platformio")
    old_core_dir = os.environ.get("PLATFORMIO_CORE_DIR")
    os.environ["PLATFORMIO_CORE_DIR"] = str(core_dir)

    def fin():
        if old_core_dir is None:
            os.environ.pop("PLATFORMIO_CORE_DIR", None)
        else:
            os.environ["PLATFORMIO_CORE_DIR"] = old_core_dir

    request.addfinalizer(fin)
    return core_dir


@pytest.fixture(scope="session", autouse=True)
def session_pio_core(request, tmpdir_factory):
    # Tests without their own core share this one. It lives under the
    # basetemp, which is per pytest-xdist worker, so workers never share
    # packages or their locks, and nothing is installed into ~/.platformio.
    # An explicitly set PLATFORMIO_CORE_DIR wins: CI sets a short one on
    # Windows, where paths under the basetemp exceed MAX_PATH for git and
    # toolchains, and the Examples workflow installs dev-platforms into it.
    core_dir = os.environ.get("PLATFORMIO_CORE_DIR")
    if core_dir:
        return core_dir
    return _isolated_pio_core(request, tmpdir_factory)


@pytest.fixture(scope="module")
def isolated_pio_core(request, tmpdir_factory):
    return _isolated_pio_core(request, tmpdir_factory)


@pytest.fixture(scope="function")
def func_isolated_pio_core(request, tmpdir_factory):
    return _isolated_pio_core(request, tmpdir_factory)


@pytest.fixture(scope="function")
def without_internet(monkeypatch):
    monkeypatch.setattr(http, "_internet_on", lambda: False)


@pytest.fixture(scope="session")
def get_pkg_latest_version():
    @functools.lru_cache()
    def wrap(spec, pkg_type=None):
        if not isinstance(spec, PackageSpec):
            spec = PackageSpec(spec)
        pkg_type = pkg_type or PackageType.LIBRARY
        client = RegistryClient()
        pkg = client.get_package(pkg_type, spec.owner, spec.name)
        return pkg["version"]["name"]

    return wrap
