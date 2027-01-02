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

import os
import tarfile

from platformio.package.unpack import TARArchiver


def _make_archiver(tmp_path, linkname, link_type=tarfile.SYMTYPE):
    archive = tmp_path / "pkg.tar"
    with tarfile.open(str(archive), "w") as tar:
        info = tarfile.TarInfo("escaped")
        info.type = link_type
        info.linkname = linkname
        tar.addfile(info)
    return TARArchiver(str(archive))


def test_is_bad_link_respects_path_boundary(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    archiver = _make_archiver(tmp_path, str(tmp_path / "dest_outside" / "secret.txt"))
    try:
        item = archiver.get_items()[0]
        assert archiver.is_bad_link(item, str(dest))
    finally:
        archiver.close()


def test_is_bad_link_allows_inner_target(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    archiver = _make_archiver(tmp_path, os.path.join("sub", "file.txt"))
    try:
        item = archiver.get_items()[0]
        assert not archiver.is_bad_link(item, str(dest))
    finally:
        archiver.close()
