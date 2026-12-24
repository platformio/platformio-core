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

# the build script of platform-native, reduced

from SCons.Script import AlwaysBuild, Default, DefaultEnvironment

env = DefaultEnvironment()

for key in ("CC", "CXX"):
    if key in env:
        del env[key]
backup_flags = {key: env.get(key, []) for key in ("CFLAGS", "CXXFLAGS")}
env.Tool("gcc")
env.Tool("g++")
env.Append(**backup_flags)

target_bin = env.BuildProgram()
AlwaysBuild(
    env.Alias(
        "exec", target_bin, env.VerboseAction("$SOURCE $PROGRAM_ARGS", "Executing")
    )
)
Default([target_bin])
