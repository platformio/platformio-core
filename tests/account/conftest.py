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

import click
import pytest


@pytest.fixture(autouse=True)
def no_real_browser(monkeypatch):
    """A test that reaches ``click.launch`` without stubbing it would open the
    page in the developer's browser: record it and fail instead"""
    opened = []
    monkeypatch.setattr(click, "launch", opened.append)
    yield
    assert not opened, "the test opened a real browser: %s" % opened
