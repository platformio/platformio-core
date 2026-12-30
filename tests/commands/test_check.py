# Copyright (c) 2019-present PlatformIO <contact@piolabs.com>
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

# pylint: disable=redefined-outer-name,unused-argument

import copy
import json
import os
import re
import sys
from unittest.mock import Mock

import click
import pytest

from platformio import fs
from platformio.check.cli import cli as cmd_check
from platformio.check.tools import base as check_base
from platformio.project.helpers import load_build_metadata

# the check tools and the "native" dev-platform
pytestmark = pytest.mark.registry

DEFAULT_CONFIG = """
[env:native]
platform = native
"""

TEST_CODE = """
#include <stdlib.h>

void run_defects() {
    /* Freeing a pointer twice */
    int* doubleFreePi = (int*)malloc(sizeof(int));
    *doubleFreePi=2;
    free(doubleFreePi);
    free(doubleFreePi); /* High */

    /* Reading uninitialized memory */
    int* uninitializedPi = (int*)malloc(sizeof(int));
    *uninitializedPi++; /* High + Medium*/
    free(uninitializedPi);

    /* Delete instead of delete [] */
    int* wrongDeletePi = new int[10];
    wrongDeletePi++;
    delete wrongDeletePi; /* High */

    /* Index out of bounds */
    int arr[10];
    for(int i=0; i < 11; i++) {
        arr[i] = 0; /* High */
    }
}

int main() {
    int uninitializedVar; /* Low */
    run_defects();
}
"""

EXPECTED_ERRORS = 5
EXPECTED_WARNINGS = 1
EXPECTED_STYLE = 4
EXPECTED_DEFECTS = EXPECTED_ERRORS + EXPECTED_WARNINGS + EXPECTED_STYLE


LOW_DEFECTS_CODE = """
#include <stdlib.h>

void unused_function(){
    int unusedVar = 0;
    int* iP = &unusedVar;
    *iP++;
}

int main() {
}
"""


@pytest.fixture(scope="module")
def loaded_metadata(tmp_path_factory):
    project_dir = tmp_path_factory.mktemp("metadata")
    (project_dir / "platformio.ini").write_text(DEFAULT_CONFIG)
    return load_build_metadata(str(project_dir), "native")


@pytest.fixture
def native_metadata(monkeypatch, loaded_metadata):
    """Build metadata of an empty "native" project instead of a SCons run

    For tests of what follows: the sources to check, the tools, the report.
    """
    monkeypatch.setattr(
        check_base, "load_build_metadata", lambda *_: copy.deepcopy(loaded_metadata)
    )


@pytest.fixture
def check_dir(tmpdir):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG)
    tmpdir.mkdir("src").join("main.cpp").write(TEST_CODE)
    return tmpdir


def count_defects(output):
    error, warning, style = 0, 0, 0
    for line in output.split("\n"):
        if "[high:error]" in line:
            error += 1
        elif "[medium:warning]" in line:
            warning += 1
        elif "[low:style]" in line:
            style += 1
    return error, warning, style


#
# Build metadata: how the project is built is how it is checked
#


def test_check_defines_and_includes_passed(clirunner, validate_cliresult, check_dir):
    result = clirunner.invoke(cmd_check, ["--project-dir", str(check_dir), "--verbose"])
    validate_cliresult(result)
    assert sum(count_defects(result.output)) == EXPECTED_DEFECTS
    assert "PLATFORMIO=" in result.output
    assert "__GNUC__" in result.output
    # at least 1 include path for default mode
    includes = [
        line for line in result.output.split("\n") if line.startswith("Includes:")
    ]
    assert includes and "-I" in includes[0]


def test_check_tool_complex_defines_handled(
    clirunner, validate_cliresult, tmpdir_factory
):
    project_dir = tmpdir_factory.mktemp("project_dir")

    project_dir.join("platformio.ini").write(DEFAULT_CONFIG + R"""
check_tool = cppcheck, clangtidy
build_flags =
    -DEXTERNAL_INCLUDE_FILE=\"test.h\"
    "-DDEFINE_WITH_SPACE="Hello World!""
""")

    src_dir = project_dir.mkdir("src")
    src_dir.join("test.h").write("""
#ifndef TEST_H
#define TEST_H
#define ARBITRARY_CONST_VALUE 10
#endif
""")

    src_dir.join("main.c").write("""
#if !defined(EXTERNAL_INCLUDE_FILE)
#error "EXTERNAL_INCLUDE_FILE is not declared!"
#else
#include EXTERNAL_INCLUDE_FILE
#endif

int main()
{
    /* Index out of bounds */
    int arr[ARBITRARY_CONST_VALUE];
    for(int i=0; i < ARBITRARY_CONST_VALUE+1; i++) {
        arr[i] = 0; /* High */
    }
    return 0;
}
""")

    result = clirunner.invoke(cmd_check, ["--project-dir", str(project_dir)])
    validate_cliresult(result)


@pytest.mark.parametrize(
    "source,options,expected,unexpected",
    [
        (
            "main.cpp",
            "build_flags = -std=c++17",
            ["__cplusplus=201703L", "--std=c++17"],
            [],
        ),
        ("main.cpp", "build_flags = -std=gnu++1y", ["--std=c++14"], []),
        (
            "main.cpp",
            "check_flags = --std=c++03\nbuild_flags = -std=c++17",
            ["--std=c++03"],
            ["--std=c++17"],
        ),
        (
            "main.c",
            "build_flags = -std=c11",
            ["--std=c11", "__STDC_VERSION__=201112L"],
            ["__cplusplus"],
        ),
    ],
    ids=["passed", "GNU is converted", "check_flags first", "C"],
)
def test_check_language_standard(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    clirunner, tmpdir, source, options, expected, unexpected
):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG + options)
    tmpdir.mkdir("src").join(source).write(TEST_CODE)
    result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir), "-v"])
    for text in expected:
        assert text in result.output
    for text in unexpected:
        assert text not in result.output


@pytest.mark.parametrize("check_tool", ["cppcheck", "clangtidy"])
def test_check_board_and_skip_packages(
    clirunner, validate_cliresult, host_platform, tmpdir_factory, check_tool
):
    project_dir = tmpdir_factory.mktemp("project dir")
    project_dir.join("platformio.ini").write(f"""
[env:test]
platform = {host_platform}
board = host_one
framework = arduino
check_tool = {check_tool}
""")
    # defects of the project with a header of the framework
    project_dir.mkdir("src").join("main.cpp").write(
        "#include <Arduino.h>\nvoid setup() {}\nvoid loop() {}\n"
        + TEST_CODE.replace("int main()", "int run()")
    )
    args = ["--project-dir", str(project_dir), "-v"]
    result = clirunner.invoke(cmd_check, args)
    validate_cliresult(result)
    assert sum(count_defects(result.output))
    assert "framework-host" in result.output
    assert "BOARD_HOST_ONE" in result.output

    result = clirunner.invoke(cmd_check, args + ["--skip-packages"])
    validate_cliresult(result)
    assert "framework-host" not in result.output


#
# Tools and report
#


@pytest.mark.usefixtures("native_metadata")
def test_check_json_output(clirunner, validate_cliresult, check_dir):
    result = clirunner.invoke(
        cmd_check, ["--project-dir", str(check_dir), "--json-output"]
    )
    validate_cliresult(result)
    output = json.loads(result.stdout.strip())
    assert isinstance(output, list)
    defects = output[0]["defects"]
    assert len(defects) == EXPECTED_DEFECTS
    expected_file = str(check_dir.join("src", "main.cpp"))
    assert expected_file in {defect["file"] for defect in defects}


@pytest.mark.parametrize("flags", [[], ["--json-output"], ["--json-output", "-v"]])
def test_check_routes_tool_output(
    clirunner, validate_cliresult, monkeypatch, tmp_path, flags
):
    (tmp_path / "platformio.ini").write_text(DEFAULT_CONFIG, encoding="utf-8")

    def check_tool(**_):
        click.echo("Warning: Failed to extract toolchain defines!")
        return False

    def create_tool(*_):
        click.echo("Installing Cppcheck...")
        tool = Mock()
        tool.check.side_effect = check_tool
        tool.get_defects.return_value = []
        return tool

    monkeypatch.setattr("platformio.check.cli.CheckToolFactory.new", create_tool)
    result = clirunner.invoke(cmd_check, ["-d", str(tmp_path), *flags])
    validate_cliresult(result)

    if "--json-output" in flags:
        report = json.loads(result.stdout)
        assert report[0]["tool"] == "cppcheck"
        assert report[0]["succeeded"]
        diagnostics = result.stderr
    else:
        assert "[PASSED]" in result.stdout
        assert not result.stderr
        diagnostics = result.stdout
    assert "Installing Cppcheck..." in diagnostics
    assert "Warning: Failed to extract toolchain defines!" in diagnostics


def test_check_json_restores_stdout_after_tool_setup_fails(
    clirunner, monkeypatch, tmp_path
):
    (tmp_path / "platformio.ini").write_text(DEFAULT_CONFIG, encoding="utf-8")

    def create_tool(*_):
        click.echo("Installing Cppcheck...")
        raise click.ClickException("Could not install Cppcheck")

    monkeypatch.setattr("platformio.check.cli.CheckToolFactory.new", create_tool)
    with clirunner.isolation():
        stdout = sys.stdout
        with pytest.raises(click.ClickException, match="Could not install Cppcheck"):
            cmd_check.main(
                ["-d", str(tmp_path), "--json-output"], standalone_mode=False
            )
        assert sys.stdout is stdout


@pytest.mark.usefixtures("native_metadata")
@pytest.mark.parametrize("option", ["--severity=high", "--silent"])
def test_check_only_high_defects(clirunner, validate_cliresult, check_dir, option):
    result = clirunner.invoke(cmd_check, ["--project-dir", str(check_dir), option])
    validate_cliresult(result)
    assert count_defects(result.output) == (EXPECTED_ERRORS, 0, 0)


@pytest.mark.usefixtures("native_metadata")
def test_check_no_source_files(clirunner, tmpdir):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG)
    tmpdir.mkdir("src")
    result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir)])
    assert result.exit_code != 0
    assert count_defects(result.output) == (0, 0, 0)


@pytest.mark.usefixtures("native_metadata")
def test_check_bad_flag_passed(clirunner, check_dir):
    result = clirunner.invoke(
        cmd_check, ["--project-dir", str(check_dir), "--flags=--UNKNOWN"]
    )
    assert result.exit_code != 0
    assert count_defects(result.output) == (0, 0, 0)


@pytest.mark.usefixtures("native_metadata")
def test_check_success_if_no_errors(clirunner, validate_cliresult, tmpdir):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG)
    tmpdir.mkdir("src").join("main.c").write(LOW_DEFECTS_CODE)
    result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir)])
    validate_cliresult(result)
    assert "[PASSED]" in result.output
    assert count_defects(result.output) == (0, 1, 1)


@pytest.mark.usefixtures("native_metadata")
def test_check_individual_flags_passed(clirunner, validate_cliresult, tmpdir):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG + """
check_tool = cppcheck, clangtidy
check_flags =
    cppcheck: --std=c++11
    clangtidy: --fix-errors
""")
    tmpdir.mkdir("src").join("main.cpp").write(TEST_CODE)
    result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir), "-v"])
    validate_cliresult(result)
    lines = result.output.split("\n")
    assert any(
        "clang-tidy" in l and "--fix" in l and "--std=c++11" not in l for l in lines
    )
    assert any(
        "cppcheck" in l and "--std=c++11" in l and "--fix" not in l for l in lines
    )


@pytest.mark.usefixtures("native_metadata")
@pytest.mark.skipif(
    sys.version_info >= (3, 14),
    reason="MISRA: DeprecationWarning: "
    "codecs.open() is deprecated since Python 3.14",
)
def test_check_cppcheck_misra_addon(clirunner, validate_cliresult, tmpdir_factory):
    check_dir = tmpdir_factory.mktemp("project")
    check_dir.join("platformio.ini").write(DEFAULT_CONFIG)
    check_dir.mkdir("src").join("main.c").write(TEST_CODE)
    check_dir.join("misra.json").write("""
{
    "script": "addons/misra.py",
    "args": ["--rule-texts=rules.txt"]
}
""")

    check_dir.join("rules.txt").write("""
Appendix A Summary of guidelines
Rule 3.1 Required
R3.1 text.
Rule 4.1 Required
R4.1 text.
Rule 10.4 Mandatory
R10.4 text.
Rule 11.5 Advisory
R11.5 text.
Rule 15.5 Advisory
R15.5 text.
Rule 15.6 Required
R15.6 text.
Rule 17.7 Required
R17.7 text.
Rule 20.1 Advisory
R20.1 text.
Rule 21.3 Required
R21.3 Found MISRA defect
Rule 21.4
R21.4 text.
""")

    result = clirunner.invoke(
        cmd_check, ["--project-dir", str(check_dir), "--flags=--addon=misra.json"]
    )

    validate_cliresult(result)
    assert "R21.3 Found MISRA defect" in result.output
    assert not os.path.isfile(os.path.join(str(check_dir), "src", "main.cpp.dump"))


@pytest.mark.usefixtures("native_metadata")
@pytest.mark.parametrize(
    "source,passes,fails",
    [("main.cpp", None, "high"), ("main.c", "high", "low")],
    ids=["high defects", "low defects"],
)
def test_check_fail_on_defect(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    clirunner, validate_cliresult, tmpdir, source, passes, fails
):
    tmpdir.join("platformio.ini").write(
        DEFAULT_CONFIG + "check_tool = cppcheck, clangtidy"
    )
    code = TEST_CODE if source == "main.cpp" else LOW_DEFECTS_CODE
    tmpdir.mkdir("src").join(source).write(code)
    args = ["--project-dir", str(tmpdir)]
    result = clirunner.invoke(
        cmd_check, args + ([f"--fail-on-defect={passes}"] if passes else [])
    )
    validate_cliresult(result)
    result = clirunner.invoke(cmd_check, args + [f"--fail-on-defect={fails}"])
    assert result.exit_code != 0


@pytest.mark.usefixtures("native_metadata")
def test_check_multiline_error(clirunner, tmpdir):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG)
    tmpdir.mkdir("src").join("main.c").write("""
#include <stdlib.h>
#error This is a multiline error message \\
that should be correctly reported \\
in both default and verbose modes.

int main() {}
""")
    for args in ([], ["-v"]):
        result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir)] + args)
        assert count_defects(result.output)[0] == 1


@pytest.mark.usefixtures("native_metadata")
@pytest.mark.parametrize("check_tool", ["cppcheck", "clangtidy"])
def test_check_result_identical_in_verbose_mode(
    clirunner, validate_cliresult, tmpdir, check_tool
):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG + f"check_tool = {check_tool}")
    tmpdir.mkdir("src").join("main.cpp").write(TEST_CODE)
    defects = []
    for args in ([], ["--verbose"]):
        result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir)] + args)
        validate_cliresult(result)
        defects.append(count_defects(result.output))
    assert defects[0] == defects[1]
    assert sum(defects[0])


#
# Files filtering functionality
#


@pytest.mark.usefixtures("native_metadata")
@pytest.mark.parametrize(
    "options,args,checked",
    [
        ("", ["--src-filters=+<src/app.cpp>"], {"src/app.cpp"}),
        ("", ["--src-filters=+<tests/*.cpp>"], {"tests/test.cpp"}),
        (
            "",
            ["--src-filters=+<src>", "--src-filters=-<src/*.cpp>"],
            {"src/uart/uart.cpp", "src/spi/spi.cpp"},
        ),
        (
            "",
            ["--src-filters=-<*> +<src/main.cpp> +<src/spi/spi.cpp>"],
            {"src/main.cpp", "src/spi/spi.cpp"},
        ),
        (
            "check_src_filters =\n  +<src/spi/*.c*>\n  +<tests/test.cpp>",
            [],
            {"src/spi/spi.cpp", "tests/test.cpp"},
        ),
        (
            "",
            ["--pattern=src/uart", "--pattern=src/spi"],
            {"src/uart/uart.cpp", "src/spi/spi.cpp"},
        ),
        (
            "check_patterns =\n  src/spi/*.c*\n  tests/test.cpp",
            [],
            {"src/spi/spi.cpp", "tests/test.cpp"},
        ),
    ],
    ids=[
        "single file",
        "glob pattern",
        "exclude pattern",
        "filter as string",
        "config",
        "legacy pattern",
        "legacy config",
    ],
)
def test_check_src_filter(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    clirunner, validate_cliresult, tmpdir, options, args, checked
):
    tmpdir.join("platformio.ini").write(DEFAULT_CONFIG + options)
    for path in (
        "src/main.cpp",
        "src/app.cpp",
        "src/uart/uart.cpp",
        "src/spi/spi.cpp",
        "tests/test.cpp",
    ):
        tmpdir.join(*path.split("/")).write(TEST_CODE, ensure=True)
    result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir)] + args)
    validate_cliresult(result)
    assert sum(count_defects(result.output)) == EXPECTED_DEFECTS * len(checked)
    assert {
        fs.to_unix_path(path)
        for path in re.findall(r"^(\S+):\d+: \[", result.output, re.MULTILINE)
    } == checked


@pytest.mark.usefixtures("native_metadata")
def test_check_src_filter_multiple_envs(clirunner, validate_cliresult, tmpdir):
    tmpdir.join("platformio.ini").write("""
[env]
check_tool = cppcheck
check_src_filters =
    +<src/*>

[env:check_sources]
platform = native

[env:check_tests]
platform = native
check_src_filters =
    +<test/*>
    """)
    tmpdir.mkdir("src").join("main.cpp").write(TEST_CODE)
    tmpdir.mkdir("test").join("test.cpp").write(TEST_CODE)

    result = clirunner.invoke(
        cmd_check, ["--project-dir", str(tmpdir), "-e", "check_tests"]
    )
    validate_cliresult(result)
    assert sum(count_defects(result.output)) == EXPECTED_DEFECTS
    assert "test.cpp" in result.output
    assert "main.cpp" not in result.output


@pytest.mark.usefixtures("native_metadata")
def test_check_sources_in_project_root(clirunner, validate_cliresult, tmpdir):
    tmpdir.join("platformio.ini").write("[platformio]\nsrc_dir = ./\n" + DEFAULT_CONFIG)
    tmpdir.join("main.cpp").write(TEST_CODE)
    tmpdir.mkdir("spi").join("uart.cpp").write(TEST_CODE)
    result = clirunner.invoke(cmd_check, ["--project-dir", str(tmpdir)])
    validate_cliresult(result)
    assert sum(count_defects(result.output)) == EXPECTED_DEFECTS * 2


@pytest.mark.usefixtures("native_metadata")
@pytest.mark.parametrize("as_pattern", [False, True], ids=["src_dir", "legacy pattern"])
def test_check_sources_in_external_dir(
    clirunner, validate_cliresult, tmpdir_factory, as_pattern
):
    project_dir = tmpdir_factory.mktemp("project")
    external_dir = tmpdir_factory.mktemp("external_src_dir")
    external_dir.join("main.cpp").write(TEST_CODE)
    config = DEFAULT_CONFIG
    args = ["--project-dir", str(project_dir)]
    if as_pattern:
        args.append("--pattern=" + str(external_dir))
    else:
        config = f"[platformio]\nsrc_dir = {external_dir}\n" + config
    project_dir.join("platformio.ini").write(config)
    result = clirunner.invoke(cmd_check, args)
    validate_cliresult(result)
    assert sum(count_defects(result.output)) == EXPECTED_DEFECTS
