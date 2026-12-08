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

# pylint: disable=protected-access,redefined-outer-name

import json
from typing import Any, Dict, List, Optional, Tuple, Type

import pytest

from platformio.cache import ContentCache
from platformio.exception import UserSideException
from platformio.registry import mirror
from platformio.registry.mirror import RegistryFileMirrorIterator, humanize_retry_after


class _FakeContentCache:
    """In memory stand in for ContentCache used by the iterator tests."""

    _store: Dict[str, str] = {}

    def __init__(self, _namespace: Optional[str] = None) -> None:
        pass

    def __enter__(self) -> "_FakeContentCache":
        return self

    def __exit__(self, *_exc: Any) -> bool:
        return False

    def get(self, key: str) -> Optional[str]:
        return type(self)._store.get(key)

    def set(self, key: str, data: str, _valid: str) -> None:
        type(self)._store[key] = data

    @staticmethod
    def key_from_args(*args: Any) -> str:
        return ContentCache.key_from_args(*args)


class _FakeResponse:
    def __init__(
        self, status_code: int, headers: Dict[str, str], body: str = ""
    ) -> None:
        self.status_code = status_code
        self.headers = headers
        self.body = body
        self.closed = False

    def json(self) -> Any:
        return json.loads(self.body)

    def close(self) -> None:
        self.closed = True


class _FakeHTTPClient:
    def __init__(self, responses: List[_FakeResponse]) -> None:
        self._responses = list(responses)
        self.requests: List[Tuple[str, str, Dict[str, Any]]] = []

    def send_request(self, method: str, path: str, **kwargs: Any) -> _FakeResponse:
        self.requests.append((method, path, kwargs))
        return self._responses.pop(0)


@pytest.fixture
def fake_cache(monkeypatch: pytest.MonkeyPatch) -> Type[_FakeContentCache]:
    _FakeContentCache._store = {}
    monkeypatch.setattr(mirror, "ContentCache", _FakeContentCache)
    return _FakeContentCache


def _install_fake_http(
    monkeypatch: pytest.MonkeyPatch, responses: List[_FakeResponse]
) -> _FakeHTTPClient:
    http_client = _FakeHTTPClient(responses)
    monkeypatch.setattr(
        RegistryFileMirrorIterator, "get_http_client", lambda _self: http_client
    )
    return http_client


def test_cache_hit_advances_visited_mirrors(
    fake_cache: Type[_FakeContentCache], monkeypatch: pytest.MonkeyPatch
) -> None:
    # A cached mirror must be recorded as visited on the cache hit path,
    # otherwise the next iteration would recompute the same cache key and
    # replay the same redirect forever when the mirror keeps failing.
    url = "https://dl.example.com/packages/tool.tar.gz"
    fake_cache._store[ContentCache.key_from_args("head", url, [])] = json.dumps(
        {
            "Location": "https://mirror-a.example.com/tool.tar.gz",
            "X-PIO-Content-SHA256": "aaa",
            "X-PIO-Mirror": "mirror-a",
        }
    )
    http_client = _install_fake_http(
        monkeypatch,
        [
            _FakeResponse(
                302,
                {
                    "Location": "https://mirror-b.example.com/tool.tar.gz",
                    "X-PIO-Mirror": "mirror-b",
                    "X-PIO-Content-SHA256": "bbb",
                },
            )
        ],
    )

    iterator = RegistryFileMirrorIterator(url)
    first = next(iterator)
    second = next(iterator)

    assert first == ("https://mirror-a.example.com/tool.tar.gz", "aaa")
    assert second == ("https://mirror-b.example.com/tool.tar.gz", "bbb")
    assert http_client.requests, "second iteration should issue a HEAD request"
    assert http_client.requests[-1][2]["params"] == {"bypass": "mirror-a"}


def test_cache_entry_without_mirror_header_falls_through(
    fake_cache: Type[_FakeContentCache], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Entries written before X-PIO-Mirror was cached lack the field; the
    # iterator must treat them as unusable and request a fresh redirect so
    # the fix self heals existing caches.
    url = "https://dl.example.com/packages/tool.tar.gz"
    fake_cache._store[ContentCache.key_from_args("head", url, [])] = json.dumps(
        {
            "Location": "https://mirror-a.example.com/tool.tar.gz",
            "X-PIO-Content-SHA256": "aaa",
        }
    )
    _install_fake_http(
        monkeypatch,
        [
            _FakeResponse(
                302,
                {
                    "Location": "https://mirror-b.example.com/tool.tar.gz",
                    "X-PIO-Mirror": "mirror-b",
                    "X-PIO-Content-SHA256": "bbb",
                },
            )
        ],
    )

    iterator = RegistryFileMirrorIterator(url)

    assert next(iterator) == ("https://mirror-b.example.com/tool.tar.gz", "bbb")


def test_head_response_caches_mirror_header(
    fake_cache: Type[_FakeContentCache], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The iterator must persist X-PIO-Mirror so later runs can tell whether
    # the cached redirect still names a mirror that has not been tried.
    url = "https://dl.example.com/packages/tool.tar.gz"
    _install_fake_http(
        monkeypatch,
        [
            _FakeResponse(
                302,
                {
                    "Location": "https://mirror-a.example.com/tool.tar.gz",
                    "X-PIO-Mirror": "mirror-a",
                    "X-PIO-Content-SHA256": "aaa",
                },
            )
        ],
    )

    iterator = RegistryFileMirrorIterator(url)
    next(iterator)

    cached = json.loads(fake_cache._store[ContentCache.key_from_args("head", url, [])])
    assert cached["X-PIO-Mirror"] == "mirror-a"
    assert cached["Location"] == "https://mirror-a.example.com/tool.tar.gz"


@pytest.mark.usefixtures("fake_cache")
def test_lookup_is_a_streamed_get(monkeypatch: pytest.MonkeyPatch) -> None:
    # A HEAD answer has no body, so the registry's error message would never
    # arrive; stream=True keeps an unexpected 200 from pulling the file
    response = _FakeResponse(
        302,
        {
            "Location": "https://mirror-a.example.com/tool.tar.gz",
            "X-PIO-Mirror": "mirror-a",
            "X-PIO-Content-SHA256": "aaa",
        },
    )
    http_client = _install_fake_http(monkeypatch, [response])

    next(RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz"))

    method, _path, kwargs = http_client.requests[0]
    assert method == "get"
    assert kwargs["allow_redirects"] is False
    assert kwargs["stream"] is True
    assert response.closed


@pytest.mark.usefixtures("fake_cache")
def test_download_limit_shows_server_message_and_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = _FakeResponse(
        429,
        {"Retry-After": "600"},
        json.dumps({"message": "Download limit exceeded. Server text."}),
    )
    _install_fake_http(monkeypatch, [response])

    with pytest.raises(UserSideException) as excinfo:
        next(RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz"))

    assert str(excinfo.value) == (
        "Download limit exceeded. Server text.\nTry again in ~10 minutes."
    )
    assert response.closed


@pytest.mark.usefixtures("fake_cache")
def test_download_limit_without_message_or_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A body that is not JSON (e.g. from a proxy) falls back to Core's own
    # text, which no longer promises a 24 hour ban
    _install_fake_http(
        monkeypatch, [_FakeResponse(429, {}, "<html>Too Many Requests</html>")]
    )

    with pytest.raises(UserSideException) as excinfo:
        next(RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz"))

    assert str(excinfo.value) == (
        "Download limit exceeded. Try again later. "
        "If this persists, contact contact@piolabs.com"
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1", "1 second"),
        ("45", "45 seconds"),
        ("60", "1 minute"),
        ("61", "2 minutes"),
        ("3600", "1 hour"),
        ("86399", "24 hours"),
        ("0", None),
        ("-5", None),
        ("Wed, 21 Oct 2026 07:28:00 GMT", None),
        ("soon", None),
        (None, None),
    ],
)
def test_humanize_retry_after(value: Optional[str], expected: Optional[str]) -> None:
    assert humanize_retry_after(value) == expected


@pytest.mark.parametrize("status_code", [403, 404, 500])
@pytest.mark.usefixtures("fake_cache")
def test_first_lookup_error_shows_server_message(
    monkeypatch: pytest.MonkeyPatch, status_code: int
) -> None:
    # Before, these ended the iteration silently and the user only saw
    # "Could not install package"
    _install_fake_http(
        monkeypatch,
        [
            _FakeResponse(
                status_code,
                {},
                json.dumps({"message": "Package or package version not found"}),
            )
        ],
    )

    with pytest.raises(UserSideException) as excinfo:
        next(RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz"))

    assert str(excinfo.value) == "Package or package version not found"


@pytest.mark.usefixtures("fake_cache")
def test_first_lookup_error_without_message(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_http(monkeypatch, [_FakeResponse(502, {}, "Bad Gateway")])

    with pytest.raises(UserSideException) as excinfo:
        next(RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz"))

    assert str(excinfo.value) == (
        "Got the unexpected status code 502 from dl.example.com"
    )


@pytest.mark.usefixtures("fake_cache")
def test_not_found_after_bypass_ends_iteration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The registry answers 404 "File not found" once every mirror is bypassed
    http_client = _install_fake_http(
        monkeypatch,
        [
            _FakeResponse(
                302,
                {
                    "Location": "https://mirror-a.example.com/tool.tar.gz",
                    "X-PIO-Mirror": "mirror-a",
                    "X-PIO-Content-SHA256": "aaa",
                },
            ),
            _FakeResponse(404, {}, json.dumps({"message": "File not found"})),
        ],
    )

    iterator = RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz")

    assert list(iterator) == [("https://mirror-a.example.com/tool.tar.gz", "aaa")]
    assert http_client.requests[-1][2]["params"] == {"bypass": "mirror-a"}


@pytest.mark.usefixtures("fake_cache")
def test_download_limit_after_bypass_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_http(
        monkeypatch,
        [
            _FakeResponse(
                302,
                {
                    "Location": "https://mirror-a.example.com/tool.tar.gz",
                    "X-PIO-Mirror": "mirror-a",
                    "X-PIO-Content-SHA256": "aaa",
                },
            ),
            _FakeResponse(
                429, {"Retry-After": "30"}, json.dumps({"message": "Limit."})
            ),
        ],
    )

    iterator = RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz")
    next(iterator)

    with pytest.raises(UserSideException) as excinfo:
        next(iterator)

    assert str(excinfo.value) == "Limit.\nTry again in ~30 seconds."
