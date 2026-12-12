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

import click

from platformio.account.token.commands.create import token_create_cmd
from platformio.account.token.commands.list import token_list_cmd
from platformio.account.token.commands.revoke import token_revoke_cmd


@click.group(
    "token",
    commands=[
        token_create_cmd,
        token_list_cmd,
        token_revoke_cmd,
    ],
    short_help="Manage API tokens",
)
def account_token_cmd():
    pass
