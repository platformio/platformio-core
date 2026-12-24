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

from platformio import cache


def test_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path))
    with cache.ContentCache() as cc:
        for key in ("first", "second"):
            assert cc.set(key, key, "1h")
        cc.delete("first")
        assert cc.get("first") is None
        assert cc.get("second") == "second"


def test_delete_expired(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORMIO_CACHE_DIR", str(tmp_path))
    with cache.ContentCache() as cc:
        assert cc.set("short", "short", "1m")
        assert cc.set("long", "long", "1h")
        now = cache.time()
        monkeypatch.setattr(cache, "time", lambda: now + 61)
        cc.delete()
        assert cc.get("short") is None
        assert cc.get("long") == "long"
