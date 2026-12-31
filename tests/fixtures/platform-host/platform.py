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
import sys

from platformio.public import PlatformBase


class HostPlatform(PlatformBase):
    def get_test_command(self, project_config, env_name, program_path):
        protocol = project_config.get("env:" + env_name, "upload_protocol")
        if protocol == "simulator":
            # "simulator.py" is a script of the test's project
            script = os.path.abspath("simulator.py")
        elif protocol == "packaged-simulator":
            # the test's project adds this package with "platform_packages"
            package_dir = self.get_package_dir("tool-host-simulator") or ""
            script = os.path.join(package_dir, "simulator.py")
        else:
            return None
        return [sys.executable, script, program_path]
