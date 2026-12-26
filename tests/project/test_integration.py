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

import json
import os
import re

from platformio.project.integration.generator import ProjectGenerator


def render_vscode_cpp_properties(defines):
    tpl_path = os.path.join(
        ProjectGenerator.get_ide_tpls_dir(),
        "vscode",
        ".vscode",
        "c_cpp_properties.json.tpl",
    )
    contents = ProjectGenerator.render_tpl(
        tpl_path,
        {
            "includes": {},
            "defines": defines,
            "cc_flags": [],
            "cxx_flags": [],
            "cc_path": "gcc",
            # keep backslashes as-is on every OS, Windows would turn them into `/`
            "to_unix_path": lambda path: path,
            "filter_includes": ProjectGenerator.filter_includes,
        },
    )
    # the generated file is JSONC, drop the leading `//` comment header
    return json.loads(re.sub(r"^//.*$", "", contents, flags=re.MULTILINE))


def test_vscode_defines_are_valid_json():
    # issue #4440: a backslash in a build flag produced an invalid JSON escape
    defines = [
        "PLATFORMIO=60118",
        "TEMPLATE_PLACEHOLDER=\"\\'\\~\\'\"",
        'WIFI_NAME="My \\"Home\\" network"',
        "PATH_SEP=\\\\",
    ]
    config = render_vscode_cpp_properties(defines)["configurations"][0]
    # the trailing empty item is part of the template
    assert config["defines"][:-1] == defines
