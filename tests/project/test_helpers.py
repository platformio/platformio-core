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

import subprocess
import sys
from pathlib import Path

import pytest

from platformio.project.config import ProjectConfig
from platformio.project.helpers import compute_project_checksum
from platformio.run.helpers import clean_build_dir


@pytest.fixture(name="project")
def fixture_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "platformio.ini").write_text(
        "[platformio]\nsrc_dir = firmware\n[env:uno]\nframework = arduino\n"
        "[env:nano]\nframework = arduino\n",
        encoding="utf8",
    )
    config = ProjectConfig(str(tmp_path / "platformio.ini"))
    for option in ("src_dir", "include_dir", "lib_dir"):
        Path(config.get("platformio", option)).mkdir()
    return config


@pytest.mark.parametrize("suffix", ["ino", "pde"])
def test_checksum_generated_sketch_lifecycle(project, suffix):
    src_dir = Path(project.get("platformio", "src_dir"))
    sketch = src_dir / f"main.{suffix}"
    sketch.write_text("void setup() {}\nvoid loop() {}\n", encoding="utf8")
    checksum = compute_project_checksum(project)
    generated = src_dir / f"main.{suffix}.cpp"
    # The converter creates the output before it has finished writing it.
    generated.touch()
    assert compute_project_checksum(project) == checksum
    generated.write_text("#include <Arduino.h>\n", encoding="utf8")
    assert compute_project_checksum(project) == checksum
    generated.unlink()
    assert compute_project_checksum(project) == checksum


@pytest.mark.parametrize("suffix", ["ino", "pde"])
@pytest.mark.parametrize(
    "directory,paired",
    [
        ("src_dir", False),
        ("src_dir/nested", True),
        ("include_dir", True),
        ("lib_dir", True),
    ],
)
def test_checksum_tracks_sketch_like_sources(project, suffix, directory, paired):
    option, _, subdir = directory.partition("/")
    directory = Path(project.get("platformio", option)) / subdir
    directory.mkdir(exist_ok=True)
    if paired:
        (directory / f"main.{suffix}").write_text("// sketch\n", encoding="utf8")
    checksum = compute_project_checksum(project)
    source = directory / f"main.{suffix}.cpp"
    source.write_text("int value;\n", encoding="utf8")
    assert compute_project_checksum(project) != checksum
    source.unlink()
    assert compute_project_checksum(project) == checksum


@pytest.mark.parametrize("name", ["main.cpp", "main.ino.cpp.bak.cpp", "main.pde.cc"])
def test_checksum_tracks_cpp_structure(project, name):
    src_dir = Path(project.get("platformio", "src_dir"))
    (src_dir / "main.ino").touch()
    (src_dir / "main.pde").touch()
    checksum = compute_project_checksum(project)
    source = src_dir / name
    source.write_text("int value;\n", encoding="utf8")
    with_source = compute_project_checksum(project)
    assert with_source != checksum
    # Contents remain the compiler's responsibility, as before this fix.
    source.write_text("int changed;\n", encoding="utf8")
    assert compute_project_checksum(project) == with_source
    renamed = source.with_name("renamed.cpp")
    source.rename(renamed)
    assert compute_project_checksum(project) not in (checksum, with_source)
    renamed.unlink()
    assert compute_project_checksum(project) == checksum


@pytest.mark.parametrize("suffix", ["ino", "pde"])
def test_checksum_requires_sketch_file(project, suffix):
    src_dir = Path(project.get("platformio", "src_dir"))
    (src_dir / f"main.{suffix}").mkdir()
    checksum = compute_project_checksum(project)
    (src_dir / f"main.{suffix}.cpp").touch()
    assert compute_project_checksum(project) != checksum


@pytest.mark.skipif(sys.platform != "win32", reason="Windows sketch discovery")
@pytest.mark.parametrize("suffix", ["INO", "PDE"])
def test_checksum_ignores_uppercase_windows_sketch_output(project, suffix):
    src_dir = Path(project.get("platformio", "src_dir"))
    (src_dir / f"main.{suffix}").touch()
    checksum = compute_project_checksum(project)
    (src_dir / f"main.{suffix}.cpp").touch()
    assert compute_project_checksum(project) == checksum


def test_checksum_keeps_paired_sources_without_arduino(project):
    for env in project.envs():
        project.set(f"env:{env}", "framework", [])
    src_dir = Path(project.get("platformio", "src_dir"))
    (src_dir / "main.ino").touch()
    checksum = compute_project_checksum(project)
    (src_dir / "main.ino.cpp").touch()
    assert compute_project_checksum(project) != checksum


def test_checksum_ignores_sanitized_converter_output(project):
    src_dir = Path(project.get("platformio", "src_dir"))
    (src_dir / "ma'in.ino").touch()
    checksum = compute_project_checksum(project)
    # InoToCPPConverter.process strips apostrophes, quotes and semicolons.
    (src_dir / "main.ino.cpp").touch()
    assert compute_project_checksum(project) == checksum


@pytest.mark.skipif(sys.platform != "win32", reason="Windows case-insensitive paths")
@pytest.mark.parametrize("option", ["include_dir", "lib_dir"])
def test_checksum_ignores_generated_output_through_case_alias(project, option):
    src_dir = Path(project.get("platformio", "src_dir"))
    project.set("platformio", option, str(src_dir).upper())
    (src_dir / "main.ino").touch()
    checksum = compute_project_checksum(project)
    (src_dir / "main.ino.cpp").touch()
    assert compute_project_checksum(project) == checksum


@pytest.mark.parametrize("suffix", ["ino", "pde"])
def test_concurrent_sketch_does_not_clean_other_environment(project, suffix):
    src_dir = Path(project.get("platformio", "src_dir"))
    (src_dir / f"main.{suffix}").write_text("void setup() {}\n", encoding="utf8")
    build_dir = Path(project.get("platformio", "build_dir"))
    clean_build_dir(str(build_dir), project)
    sentinel = build_dir / "uno" / "active.o"
    sentinel.parent.mkdir()
    sentinel.write_bytes(b"active build")
    checksum = (build_dir / "project.checksum").read_text(encoding="utf8")
    # Hold the preprocessing window open until the second command has completed.
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import pathlib, sys; p = pathlib.Path(sys.argv[1]); "
            "p.write_text('#include <Arduino.h>\\n'); "
            "print('ready', flush=True); sys.stdin.readline(); p.unlink()",
            str(src_dir / f"main.{suffix}.cpp"),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as worker:
        try:
            assert worker.stdout.readline().strip() == "ready"
            clean_build_dir(str(build_dir), project)
            assert (
                sentinel.is_file()
            ), "background cleanup removed the active environment"
            assert (build_dir / "project.checksum").read_text(
                encoding="utf8"
            ) == checksum
        finally:
            try:
                _, errors = worker.communicate("done\n", timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.communicate()
                raise
        assert worker.returncode == 0, errors
    assert compute_project_checksum(project) == checksum
    # A genuine source addition must still invalidate and clean the build tree.
    (src_dir / "added.cpp").touch()
    clean_build_dir(str(build_dir), project)
    assert not sentinel.exists()
