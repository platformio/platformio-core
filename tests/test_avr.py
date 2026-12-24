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

"""Real embedded packages end to end: a dev-platform, toolchain and framework.

One small platform stands for all: the rest of the suite builds with the host
compiler (tests/fixtures/platform-host), and other platforms are built by
tests/test_examples.py. The packages are installed once for the module.
"""

import os
import shutil

import pytest

from platformio import fs
from platformio.check.cli import cli as cmd_check
from platformio.commands.ci import cli as cmd_ci
from platformio.package.commands.install import package_install_cmd
from platformio.project.commands.init import project_init_cmd
from platformio.test.cli import cli as cmd_test

pytestmark = [pytest.mark.integration, pytest.mark.registry]

INO_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "misc", "ino2cpp", "examples"
)


@pytest.fixture(scope="module", autouse=True)
def packages_dir_with_spaces(isolated_pio_core):
    # toolchain paths with spaces must work in every command
    packages_dir = str(isolated_pio_core.join("pio pkg dir"))
    os.environ["PLATFORMIO_PACKAGES_DIR"] = packages_dir
    yield
    del os.environ["PLATFORMIO_PACKAGES_DIR"]


def test_ci_sketch_with_library(clirunner, validate_cliresult, tmp_path):
    result = clirunner.invoke(
        package_install_cmd,
        ["-g", "--storage-dir", str(tmp_path), "-l", "paulstoffregen/OneWire"],
    )
    validate_cliresult(result)
    library_dir = tmp_path / "OneWire"
    sketch = library_dir / "examples" / "DS2408_Switch" / "DS2408_Switch.ino"
    result = clirunner.invoke(
        cmd_ci, [str(sketch), "-l", str(library_dir), "-b", "uno", "-b", "leonardo"]
    )
    validate_cliresult(result)


@pytest.mark.parametrize(
    "example,expected",
    [
        (
            "basic",
            [
                'basic.ino:16:14: warning: #warning "Line number is 16"',
                'basic.ino:46:2: warning: #warning "Line number is 46"',
            ],
        ),
        ("multifiles", []),
        ("strmultilines", ['main.ino:75:2: warning: #warning "Line 75"']),
    ],
)
def test_ino_to_cpp(clirunner, validate_cliresult, example, expected):
    result = clirunner.invoke(cmd_ci, [os.path.join(INO_DIR, example), "-b", "uno"])
    validate_cliresult(result)
    for text in expected:
        assert text in result.output


@pytest.mark.parametrize("check_tool", ["cppcheck", "clangtidy"])
def test_check(clirunner, validate_cliresult, tmpdir_factory, check_tool):
    project_dir = tmpdir_factory.mktemp("project dir")
    project_dir.join("platformio.ini").write(f"""
[env:uno]
platform = atmelavr
board = uno
framework = arduino
check_tool = {check_tool}
""")
    project_dir.mkdir("src").join("main.c").write("""
#include <stdlib.h>

void unused_function(int val){
    int unusedVar = 0;
    int* iP = &unusedVar;
    *iP++;
}

int main() {
}
""")
    args = ["--project-dir", str(project_dir), "-v"]
    result = clirunner.invoke(cmd_check, args)
    validate_cliresult(result)
    # the toolchain's own defines were extracted
    assert "__AVR_ATmega328P__" in result.output
    assert "pio pkg dir/framework-arduino-avr" in fs.to_unix_path(result.output)
    assert "[low:style]" in result.output or "[medium:warning]" in result.output

    result = clirunner.invoke(cmd_check, args + ["--skip-packages"])
    validate_cliresult(result)
    assert "framework-arduino-avr" not in result.output


def test_unit_testing_build(clirunner, validate_cliresult, tmp_path):
    project_dir = tmp_path / "project"
    shutil.copytree(
        os.path.join("examples", "unit-testing", "calculator"), str(project_dir)
    )
    result = clirunner.invoke(
        cmd_test,
        ["-d", str(project_dir), "-e", "uno"]
        + ["--without-uploading", "--without-testing"],
    )
    validate_cliresult(result)


def test_init_ide(clirunner, validate_cliresult, tmpdir):
    result = clirunner.invoke(
        project_init_cmd, ["-d", str(tmpdir), "--ide", "vscode", "-b", "uno"]
    )
    validate_cliresult(result)
    assert (
        "framework-arduino-avr"
        in tmpdir.join(".vscode", "c_cpp_properties.json").read()
    )
