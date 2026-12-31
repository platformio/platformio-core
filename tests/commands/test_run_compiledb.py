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

import pytest

from platformio.run.cli import cli as cmd_run

pytestmark = pytest.mark.registry


def _make_project(tmpdir, with_tests=True):
    tmpdir.join("platformio.ini").write("""
[env:native]
platform = native
""")
    src_dir = tmpdir.mkdir("src")
    src_dir.join("calc.c").write("""
#include "calc.h"

int add(int a, int b) { return a + b; }
""")
    src_dir.join("calc.h").write("""
int add(int a, int b);
""")
    if not with_tests:
        return
    tmpdir.mkdir("test").mkdir("test_calc").join("test_add.c").write("""
#include <unity.h>
#include "calc.h"

void test_add(void) { TEST_ASSERT_EQUAL_INT(3, add(1, 2)); }

int main(void) {
    UNITY_BEGIN();
    RUN_TEST(test_add);
    return UNITY_END();
}
""")


def _compiledb_entries(project_dir):
    with open(str(project_dir.join("compile_commands.json")), encoding="utf8") as fp:
        return json.load(fp)


def _normalize(path):
    return path.replace("\\", "/")


def test_compiledb_includes_test_sources(clirunner, validate_cliresult, tmpdir):
    _make_project(tmpdir)
    result = clirunner.invoke(
        cmd_run, ["--project-dir", str(tmpdir), "-t", "compiledb"]
    )
    validate_cliresult(result)

    entries = _compiledb_entries(tmpdir)
    files = [_normalize(entry["file"]) for entry in entries]
    assert any(path.endswith("src/calc.c") for path in files), files
    assert any(path.endswith("test/test_calc/test_add.c") for path in files), files

    test_entry = next(
        entry
        for entry in entries
        if _normalize(entry["file"]).endswith("test/test_calc/test_add.c")
    )
    command = _normalize(test_entry["command"])
    assert "Unity/src" in command, command
    assert "test/test_calc" in command, command


def test_compiledb_includes_filtered_out_test_suites(
    clirunner, validate_cliresult, tmpdir
):
    _make_project(tmpdir)
    tmpdir.join("platformio.ini").write("""
[env:native]
platform = native
test_filter = test_*
test_ignore = test_excluded
""")
    tmpdir.join("test").mkdir("test_excluded").join("excluded.c").write("""
#include <unity.h>

void test_excluded(void) { TEST_ASSERT_EQUAL_INT(1, 1); }

int main(void) {
    UNITY_BEGIN();
    RUN_TEST(test_excluded);
    return UNITY_END();
}
""")
    result = clirunner.invoke(
        cmd_run, ["--project-dir", str(tmpdir), "-t", "compiledb"]
    )
    validate_cliresult(result)

    entries = _compiledb_entries(tmpdir)
    files = [_normalize(entry["file"]) for entry in entries]
    assert any(path.endswith("test/test_calc/test_add.c") for path in files), files
    assert any(path.endswith("test/test_excluded/excluded.c") for path in files), files


def test_compiledb_without_tests_unchanged(clirunner, validate_cliresult, tmpdir):
    _make_project(tmpdir, with_tests=False)
    result = clirunner.invoke(
        cmd_run, ["--project-dir", str(tmpdir), "-t", "compiledb"]
    )
    validate_cliresult(result)

    entries = _compiledb_entries(tmpdir)
    files = [_normalize(entry["file"]) for entry in entries]
    assert any(path.endswith("src/calc.c") for path in files), files
    assert not any("unity_config" in path for path in files), files


def test_compiledb_with_test_target_does_not_build_program(
    clirunner, validate_cliresult, tmpdir
):
    _make_project(tmpdir)
    result = clirunner.invoke(
        cmd_run,
        ["--project-dir", str(tmpdir), "-t", "compiledb", "-t", "__test"],
    )
    validate_cliresult(result)
    assert "Linking" not in result.output

    files = [_normalize(entry["file"]) for entry in _compiledb_entries(tmpdir)]
    assert any(path.endswith("test/test_calc/test_add.c") for path in files), files
    assert any(path.endswith("src/calc.c") for path in files), files
