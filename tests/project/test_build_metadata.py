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

from pathlib import Path

import pytest

from platformio import app
from platformio.project.helpers import load_build_metadata
from platformio.test.cli import cli as pio_test_cmd


@pytest.mark.registry
@pytest.mark.usefixtures("host_platform")
@pytest.mark.parametrize("simulated", [False, True])
def test_program_path_of_running_test(
    clirunner, validate_cliresult, tmp_path: Path, simulated
):
    """The path of a renamed program comes from the build metadata, which has to be
    loaded with the project configuration and the name of the running test"""
    test_dir = tmp_path / "test" / "test_a"
    test_dir.mkdir(parents=True)
    (test_dir / "unity_config.h").write_text(
        "#include <stdio.h>\n#define UNITY_OUTPUT_CHAR(c) putchar(c)\n",
        encoding="utf8",
    )
    (test_dir / "t.c").write_text(
        """
#include <unity.h>
void setUp(void) {}
void tearDown(void) {}
void test_one(void) { TEST_ASSERT_EQUAL(1, 1); }
int main(void) { UNITY_BEGIN(); RUN_TEST(test_one); return UNITY_END(); }
""",
        encoding="utf8",
    )
    (tmp_path / "simulator.py").write_text(
        "import subprocess, sys\nsubprocess.run(sys.argv[1:2], check=True)",
        encoding="utf8",
    )
    (tmp_path / "rename.py").write_text(
        "Import('env')\n"
        "env.Replace(PROGNAME='renamed_' + env['PIOTEST_RUNNING_NAME'])",
        encoding="utf8",
    )
    (tmp_path / "platformio.ini").write_text(
        "[env:default]\nplatform = native\n", encoding="utf8"
    )
    custom_conf = tmp_path / "custom.ini"
    custom_conf.write_text(
        "[env:custom]\nbuild_type = test\nextra_scripts = pre:rename.py\n"
        + (
            "platform = host\nboard = host_one\nupload_protocol = simulator\n"
            if simulated
            else "platform = native\n"
        ),
        encoding="utf8",
    )
    result = clirunner.invoke(
        pio_test_cmd, ["-d", str(tmp_path), "-c", str(custom_conf), "-vv"]
    )
    validate_cliresult(result)
    assert "test_one:PASS" in result.output


@pytest.mark.registry
def test_custom_project_conf(monkeypatch, tmp_path: Path):
    """`pio check -c` and `pio debug -c` load the build metadata this way"""
    for name in ("platformio", "custom"):
        (tmp_path / f"{name}.ini").write_text(
            f"[env:native]\nplatform = native\nbuild_flags = -D CONF_{name}\n",
            encoding="utf8",
        )
    custom_conf = str(tmp_path / "custom.ini")
    monkeypatch.setitem(app.SESSION_VARS, "custom_project_conf", custom_conf)
    for cache in (False, True):
        metadata = load_build_metadata(str(tmp_path), "native", cache=cache)
        assert "CONF_custom" in metadata["defines"]
        assert app.get_session_var("custom_project_conf") == custom_conf


@pytest.mark.registry
def test_custom_project_conf_for_each_test(
    clirunner, validate_cliresult, tmp_path: Path
):
    for name in ("test_a", "test_b"):
        test_dir = tmp_path / "test" / name
        test_dir.mkdir(parents=True)
        (test_dir / "t.c").write_text(
            """
#include <unity.h>
void setUp(void) {}
void tearDown(void) {}
void test_one(void) { TEST_ASSERT_EQUAL(1, 1); }
int main(void) { UNITY_BEGIN(); RUN_TEST(test_one); return UNITY_END(); }
""",
            encoding="utf8",
        )
    (tmp_path / "platformio.ini").write_text(
        "[env:default]\nplatform = native\n", encoding="utf8"
    )
    custom_conf = tmp_path / "custom.ini"
    custom_conf.write_text("[env:custom]\nplatform = native\n", encoding="utf8")
    result = clirunner.invoke(
        pio_test_cmd, ["-d", str(tmp_path), "-c", str(custom_conf)]
    )
    validate_cliresult(result)
    assert "2 test cases: 2 succeeded" in result.output
