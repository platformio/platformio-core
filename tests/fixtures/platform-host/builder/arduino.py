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

from SCons.Script import DefaultEnvironment

env = DefaultEnvironment()
framework_dir = env.PioPlatform().get_package_dir("framework-host")
assert framework_dir

env.Append(
    CPPDEFINES=["ARDUINO"],
    CPPPATH=[os.path.join(framework_dir, "core")],
)
env.BuildSources(
    os.path.join("$BUILD_DIR", "FrameworkArduino"), os.path.join(framework_dir, "core")
)
