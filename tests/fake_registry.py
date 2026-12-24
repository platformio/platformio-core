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

"""The PlatformIO Registry in memory, for tests of package management.

It replaces only the network: `FakeRegistry.send` stands in for
`requests.adapters.HTTPAdapter.send`, so the registry client, the mirror lookup,
the download, the checksum and the unpacking are the real ones. Git clones of
"https://github.com/" go to local repositories (see `git_config`).

`registry/test_contract.py` compares its answers with the live registry.
"""

import hashlib
import io
import json
import re
import subprocess
import tarfile
import zipfile
from urllib.parse import parse_qs, unquote, urlparse

import requests
import urllib3

from platformio import __registry_mirror_hosts__

API_HOSTS = ["api.%s" % host for host in __registry_mirror_hosts__]
DOWNLOAD_HOST = "dl.%s" % __registry_mirror_hosts__[0]
MIRROR_HOST = "mirror.example.com"
SEARCH_LIMIT = 10
RELEASED_AT = "2026-01-02T03:04:05Z"


def make_tarball(files):
    """A package archive from {path: text}; paths under "bin/" are executable."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, text in files.items():
            data = text.encode("utf8")
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = 0o755 if path.startswith("bin/") else 0o644
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return buffer.getvalue()


class FakeRegistry:
    def __init__(self, repos_dir):
        self.repos_dir = repos_dir
        self.requests = []  # URLs, in order
        self._packages = {}  # (owner, type, name) in lower case => package
        self._boards = []
        self._files = {}  # URL without a scheme => content

    #
    # Content
    #

    def add_package(  # pylint: disable=too-many-arguments
        self, type_, owner, name, version, files, *, system="*", **fields
    ):
        """Publish a version; versions of a package go from old to new."""
        filename = "%s-%s.tar.gz" % (name, version)
        content = make_tarball(files)
        path = "/download/%s/%s/%s/%s/%s" % (owner, type_, name, version, filename)
        self._files[MIRROR_HOST + path] = content
        key = (owner.lower(), type_, name.lower())
        if key not in self._packages:
            self._packages[key] = {
                "id": 1000 + len(self._packages),
                "type": type_,
                "tier": "community",
                "owner": {"username": owner},
                "name": name,
                "description": "%s package" % name,
                "versions": [],
            }
        package = self._packages[key]
        package.update(fields)
        package["version"] = {
            "name": version,
            "unpacked_size": sum(len(text) for text in files.values()),
            "released_at": RELEASED_AT,
            "files": [
                {
                    "name": filename,
                    "size": len(content),
                    "checksum": {"sha256": hashlib.sha256(content).hexdigest()},
                    "system": system,
                    "download_url": "https://" + DOWNLOAD_HOST + path,
                }
            ],
        }
        package["versions"].insert(0, package["version"])

    def add_library(self, spec, version, dependencies=None, **fields):
        owner, name = spec.split("/")
        manifest = {"name": name, "version": version}
        if dependencies:
            manifest["dependencies"] = dependencies
        self.add_package(
            "library",
            owner,
            name,
            version,
            {"library.json": json.dumps(manifest), "src/lib.h": "#pragma once\n"},
            **fields,
        )

    def add_tool(self, name, version, files=None, **fields):
        manifest = {"name": name, "version": version}
        if "system" in fields:
            manifest["system"] = fields["system"]
        self.add_package(
            "tool",
            "platformio",
            name,
            version,
            {"package.json": json.dumps(manifest), **(files or {})},
            **fields,
        )

    def add_platform(self, manifest, boards=None, files=None, **fields):
        boards = boards or {}
        self.add_package(
            "platform",
            "platformio",
            manifest["name"],
            manifest["version"],
            {
                "platform.json": json.dumps(manifest),
                **{
                    "boards/%s.json" % id_: json.dumps(board)
                    for id_, board in boards.items()
                },
                **(files or {}),
            },
            title=manifest["title"],
            frameworks=sorted(manifest.get("frameworks", {})),
            **fields,
        )
        self._boards = [b for b in self._boards if b["platform"] != manifest["name"]]
        for id_, board in boards.items():
            self._boards.append(
                {
                    "id": id_,
                    "name": board["name"],
                    "platform": manifest["name"],
                    "mcu": board["build"]["mcu"].upper(),
                    "fcpu": int(board["build"]["f_cpu"].rstrip("L")),
                    "ram": board["upload"]["maximum_ram_size"],
                    "rom": board["upload"]["maximum_size"],
                    "frameworks": board["frameworks"],
                    "vendor": board["vendor"],
                    "url": board["url"],
                }
            )

    def add_file(self, url, content):
        """Serve a file that does not come from the registry."""
        self._files[url.split("://", 1)[1]] = content

    def add_git_repo(self, path, revisions):
        """Create https://github.com/<path>.git from [(tag, files)].

        Returns the short revision of each tag.
        """
        repo_dir = self.repos_dir / (path + ".git")
        repo_dir.mkdir(parents=True)

        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "user.name=test", "-c", "user.email=test@example.com"]
                + list(args),
                cwd=str(repo_dir),
                stderr=subprocess.DEVNULL,
            ).decode()

        git("init", "--quiet")
        result = {}
        for tag, files in revisions:
            for name, text in files.items():
                file_path = repo_dir / name
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_text(text, encoding="utf8")
            git("add", "--all")
            git("commit", "--quiet", "--no-verify", "--no-gpg-sign", "-m", tag)
            git("tag", "--no-sign", tag)
            result[tag] = git("rev-parse", "--short", "HEAD").strip()
        return result

    def git_config(self):
        """A git configuration that clones "https://github.com/" from here."""
        return '[url "%s/"]\n\tinsteadOf = https://github.com/\n' % (
            self.repos_dir.resolve().as_uri()
        )

    def latest(self, type_, spec):
        owner, name = spec.lower().split("/")
        return self._packages[(owner, type_, name)]["version"]["name"]

    #
    # HTTP
    #

    def send(self, request):
        """Answer a `requests.PreparedRequest`."""
        self.requests.append(request.url)
        url = urlparse(request.url)
        path = unquote(url.path)
        if url.netloc in API_HOSTS:
            params = {key: values[-1] for key, values in parse_qs(url.query).items()}
            return self._api(request, path, params)
        if url.netloc == DOWNLOAD_HOST and path.startswith("/download/"):
            content = self._files.get(MIRROR_HOST + path)
            if content is None:
                return _response(request, 404, b"{}")
            return _response(
                request,
                302,
                headers={
                    "Location": "https://%s%s" % (MIRROR_HOST, url.path),
                    "X-PIO-Mirror": "mirror",
                    "X-PIO-Content-SHA256": hashlib.sha256(content).hexdigest(),
                },
            )
        content = self._files.get(url.netloc + path)
        if content is None:
            raise AssertionError("The fake registry has nothing at %s" % request.url)
        headers = {}
        if url.netloc == MIRROR_HOST:  # GitHub does not send the size of archives
            headers["Content-Length"] = str(len(content))
        return _response(request, 200, content, headers=headers)

    def _api(self, request, path, params):
        result = None
        parts = path.strip("/").split("/")
        if path == "/v3/search":
            result = self._search(params.get("query", ""), int(params.get("page", 1)))
        elif path.startswith("/v3/packages/"):
            key = tuple(path[len("/v3/packages/") :].split("/", 2))
            result = self._get_package(key, params.get("version"))
        elif path == "/v2/boards":
            result = self._boards
        elif path == "/v2/platforms":
            result = [
                self._legacy_platform(package)
                for package in self._packages.values()
                if package["type"] == "platform"
            ]
        elif path == "/v2/lib/search":
            found = self._search("type:library " + params["query"], 1)
            result = {
                "page": 1,
                "perpage": SEARCH_LIMIT,
                "total": found["total"],
                "items": [
                    {"id": item["id"], "name": item["name"]} for item in found["items"]
                ],
            }
        elif parts[:3] == ["v2", "lib", "info"]:
            for package in self._packages.values():
                if package["id"] == int(parts[3]):
                    result = {"id": package["id"], "name": package["name"]}
        elif path == "/v2/lib/stats":
            result = {"updated": [], "added": []}
        else:
            raise AssertionError("The fake registry does not know %s" % request.url)
        if result is None:
            return _response(request, 404, b'{"message": "Package not found"}')
        return _response(
            request,
            200,
            json.dumps(result).encode(),
            headers={"Content-Type": "application/json"},
        )

    def _get_package(self, key, version=None):
        package = self._packages.get(key)
        if not package or not version:
            return package
        for item in package["versions"]:
            if item["name"] == version:
                return {**package, "version": item}
        return None

    def _search(self, query, page):
        """Qualifiers (`name:"foo"`) must all match, words match the name."""
        qualifiers = re.findall(r'(\w+):(?:"([^"]*)"|(\S+))', query)
        words = re.sub(r'\w+:("[^"]*"|\S+)', "", query).lower().split()

        def matches(package):
            fields = {
                "id": [str(package["id"])],
                "type": [package["type"]],
                "owner": [package["owner"]["username"].lower()],
                "name": [package["name"].lower()],
                "platform": package.get("platforms") or ["*"],
                "framework": package.get("frameworks") or ["*"],
            }
            wanted = {}
            for key, quoted, plain in qualifiers:
                wanted.setdefault(key, set()).add((quoted or plain).lower())
            return all(
                "*" in fields[key] or values & set(fields[key])
                for key, values in wanted.items()
            ) and all(word in package["name"].lower() for word in words)

        found = [package for package in self._packages.values() if matches(package)]
        start = (page - 1) * SEARCH_LIMIT
        return {
            "page": page,
            "limit": SEARCH_LIMIT,
            "total": len(found),
            "items": [
                {key: value for key, value in package.items() if key != "versions"}
                for package in found[start : start + SEARCH_LIMIT]
            ],
        }

    @staticmethod
    def _legacy_platform(package):
        return {
            "ownername": package["owner"]["username"],
            "name": package["name"],
            "title": package["title"],
            "description": package["description"],
            "license": "Apache-2.0",
            "homepage": "https://example.com",
            "url": "https://example.com",
            "repository": "https://example.com/%s.git" % package["name"],
            "frameworks": package["frameworks"],
            "packages": [],
            "forDesktop": False,
            "versions": [version["name"] for version in package["versions"]],
        }


def _response(request, status, content=b"", headers=None):
    response = requests.Response()
    response.status_code = status
    response.request = request
    response.url = request.url
    response.headers.update(headers or {})
    response.raw = urllib3.HTTPResponse(
        body=io.BytesIO(content), status=status, headers=headers, preload_content=False
    )
    response.encoding = "utf-8"
    return response
