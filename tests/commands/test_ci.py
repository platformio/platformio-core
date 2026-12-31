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

import os

import pytest

from platformio.commands.ci import cli as cmd_ci

SKETCH = """
#include <Arduino.h>
#if !defined(BOARD_HOST_ONE) && !defined(BOARD_HOST_TWO)
#error "no board"
#endif
void setup() {}
void loop() {}
"""


def test_ci_empty(clirunner):
    result = clirunner.invoke(cmd_ci)
    assert result.exit_code != 0
    assert "Invalid value: Missing argument 'src'" in result.output


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
def test_ci_boards(clirunner, validate_cliresult, tmp_path):
    (tmp_path / "main.cpp").write_text(SKETCH)
    build_dir = tmp_path / "build"
    args = [str(tmp_path / "main.cpp"), "--build-dir", str(build_dir)]
    result = clirunner.invoke(cmd_ci, args + ["-b", "host_one", "-b", "host_two"])
    validate_cliresult(result)
    assert "board: host_one" in result.output
    assert "board: host_two" in result.output
    assert not build_dir.exists()


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
def test_ci_keep_build_dir(clirunner, validate_cliresult, tmp_path):
    # an Arduino project split in two directories
    for name in ("setup", "loop"):
        (tmp_path / name).mkdir()
        (tmp_path / name / (name + ".cpp")).write_text(
            "#include <Arduino.h>\nvoid %s() {}\n" % name
        )
    build_dir = tmp_path / "build"
    # two times, to detect possible "AlreadyExists" errors; the boards add up
    for board in ("host_one", "host_two"):
        result = clirunner.invoke(
            cmd_ci,
            [str(tmp_path / "setup"), str(tmp_path / "loop")]
            + ["-b", board, "--build-dir", str(build_dir), "--keep-build-dir"],
        )
        validate_cliresult(result)
        assert (build_dir / "platformio.ini").is_file()
    assert "board: host_one" in result.output
    assert "board: host_two" in result.output


@pytest.mark.registry
def test_ci_project_conf(clirunner, validate_cliresult, tmp_path):
    lib_dir = tmp_path / "mylib"
    src_dir = tmp_path / "mysrc"
    lib_dir.mkdir()
    src_dir.mkdir()
    (lib_dir / "mylib.h").write_text("#define MYLIB 1\n")
    (src_dir / "main.c").write_text("#include <mylib.h>\nint main() { return 0; }\n")
    (src_dir / "broken.c").write_text("#error excluded\n")
    project_conf = tmp_path / "custom.ini"
    # the build uses its own directories, not those of the project
    project_conf.write_text("""
[platformio]
src_dir = other

[env:first]
platform = native

[env:second]
platform = unknown
""")
    build_dir = tmp_path / "build"
    result = clirunner.invoke(
        cmd_ci,
        [str(src_dir), "-l", str(lib_dir), "-c", str(project_conf), "-e", "first"]
        + ["--exclude", os.path.join("src", "broken.c")]
        + ["--build-dir", str(build_dir), "--keep-build-dir"],
    )
    validate_cliresult(result)
    assert "platform: native" in result.output
    # one directory of sources is copied as "src"
    assert (build_dir / "src" / "main.c").is_file()
    assert "src_dir" not in (build_dir / "platformio.ini").read_text()
