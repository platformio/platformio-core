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

# pylint: disable=redefined-outer-name

import os
from urllib.parse import urlparse

import pytest
import requests
from click.testing import CliRunner

from platformio import http
from platformio.package.manager.library import LibraryPackageManager
from platformio.package.manager.platform import PlatformPackageManager
from platformio.package.manager.tool import ToolPackageManager
from tests import fake_packages
from tests.fake_registry import FakeRegistry


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: installs toolchains or frameworks, or builds for an embedded "
        "board; deselect with '-m \"not integration\"'",
    )
    config.addinivalue_line(
        "markers",
        "registry: uses the live PlatformIO Registry; tests without this marker "
        "can't reach the network and use the `fake_registry` fixture instead",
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


@pytest.fixture(scope="session")
def host_platform(session_pio_core):  # pylint: disable=unused-argument
    """The dev-platform "host" in the session's core

    It has boards ("host_one", "host_two") and an "arduino" framework, but builds
    with the compiler of the host: no toolchain or framework to download.
    """
    fixtures_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
    for name in ("framework-host", "tool-host-uploader"):
        ToolPackageManager().install("file://%s" % os.path.join(fixtures_dir, name))
    PlatformPackageManager().install(
        "file://%s" % os.path.join(fixtures_dir, "platform-host")
    )
    return "host"


@pytest.fixture(scope="function")
def without_internet(monkeypatch):
    monkeypatch.setattr(http, "_internet_on", lambda: False)


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    """Without the "registry" marker a test reaches only local servers.

    Core survives many network errors, so the test fails at its end as well.
    Child processes (git, SCons) are not covered.
    """
    if request.node.get_closest_marker("registry"):
        yield
        return
    refused = []
    adapter_send = requests.adapters.HTTPAdapter.send

    def send(self, prepared, *args, **kwargs):
        if urlparse(prepared.url).hostname in ("127.0.0.1", "localhost"):
            return adapter_send(self, prepared, *args, **kwargs)
        refused.append(prepared.url)
        raise requests.exceptions.ConnectionError("No network in tests")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    yield
    assert not refused, (
        "the test reached the network: use the `fake_registry` fixture or "
        'the "registry" marker: %s' % refused
    )


@pytest.fixture(scope="session")
def _session_fake_registry(tmp_path_factory):
    registry = FakeRegistry(tmp_path_factory.mktemp("repos"))
    registry.revisions = fake_packages.add_all(registry)
    git_config = registry.repos_dir / "gitconfig"
    git_config.write_text(registry.git_config(), encoding="utf8")
    return registry, git_config


@pytest.fixture
def fake_registry(  # pylint: disable=unused-argument
    _session_fake_registry, no_network, func_isolated_pio_core, tmp_path, monkeypatch
):
    """The registry of tests/fake_packages.py, with an empty core and cache"""
    registry, git_config = _session_fake_registry
    registry.requests.clear()
    monkeypatch.setattr(
        requests.adapters.HTTPAdapter,
        "send",
        lambda _self, prepared, **_kwargs: registry.send(prepared),
    )
    monkeypatch.setattr(http, "_internet_on", lambda: True)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(git_config))
    cache_dir = tmp_path / ".cache"
    cache_dir.mkdir()
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(cache_dir))
    # memoized for seconds, longer than a test takes
    LibraryPackageManager.get_builtin_libs.reset()
    PlatformPackageManager.get_installed_boards.reset()  # pylint: disable=no-member
    return registry
