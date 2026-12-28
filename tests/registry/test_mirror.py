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

# pylint: disable=protected-access,redefined-outer-name

import json
import time
from typing import Any, Dict, List, Optional, Tuple, Type, Union

import pytest
import requests

from platformio.account.client import (
    AccountClient,
    AccountNotAuthorized,
    AccountServiceUnavailable,
)
from platformio.cache import ContentCache
from platformio.exception import UserSideException
from platformio.http import HTTPClientError
from platformio.registry import mirror
from platformio.registry.mirror import (
    RegistryDownloadLimitError,
    RegistryFileMirrorIterator,
    fetch_registry_token,
    humanize_retry_after,
    is_registry_download_url,
    link_cache_valid,
    send_with_registry_token,
)


class _FakeContentCache:
    """In memory stand in for ContentCache used by the iterator tests."""

    _store: Dict[str, str] = {}
    _valid: Dict[str, str] = {}

    def __init__(self, _namespace: Optional[str] = None) -> None:
        pass

    def __enter__(self) -> "_FakeContentCache":
        return self

    def __exit__(self, *_exc: Any) -> bool:
        return False

    def get(self, key: str) -> Optional[str]:
        return type(self)._store.get(key)

    def set(self, key: str, data: str, valid: str) -> None:
        type(self)._store[key] = data
        type(self)._valid[key] = valid

    def delete(self, key: str) -> None:
        type(self)._store.pop(key, None)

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
    def __init__(self, responses: List[Union[_FakeResponse, Exception]]) -> None:
        self._responses = list(responses)
        self.requests: List[Tuple[str, str, Dict[str, Any]]] = []

    def send_request(self, method: str, path: str, **kwargs: Any) -> _FakeResponse:
        self.requests.append((method, path, kwargs))
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture
def fake_cache(monkeypatch: pytest.MonkeyPatch) -> Type[_FakeContentCache]:
    _FakeContentCache._store = {}
    _FakeContentCache._valid = {}
    monkeypatch.setattr(mirror, "ContentCache", _FakeContentCache)
    return _FakeContentCache


@pytest.fixture(autouse=True)
def no_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORMIO_SETTING_ENABLE_TELEMETRY", "no")


@pytest.fixture(autouse=True)
def no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    # logged out, unless a test gives a token
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: None)


def _redirect(mirror_id: str, location: Optional[str] = None) -> _FakeResponse:
    return _FakeResponse(
        302,
        {
            "Location": location or "https://%s.example.com/tool.tar.gz" % mirror_id,
            "X-PIO-Mirror": mirror_id,
            "X-PIO-Content-SHA256": "sha-%s" % mirror_id,
        },
    )


def _retries_exhausted() -> HTTPClientError:
    # what HTTPClient raises when every host kept answering 503
    try:
        raise HTTPClientError("Could not connect") from requests.exceptions.RetryError()
    except HTTPClientError as exc:
        return exc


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


@pytest.mark.usefixtures("fake_cache")
def test_download_limit_is_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    # with a token, a 429 is not repeated anonymously and not retried
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: "tok")
    message = "Limit. https://docs.piolabs.com/account"
    http_client = _install_fake_http(
        monkeypatch, [_FakeResponse(429, {}, json.dumps({"message": message}))]
    )

    with pytest.raises(RegistryDownloadLimitError) as excinfo:
        next(RegistryFileMirrorIterator("https://dl.example.com/packages/tool.tar.gz"))

    assert str(excinfo.value) == message
    assert len(http_client.requests) == 1


DOWNLOAD_URL = "https://dl.registry.piolabs.com/download/o/tool/t/1.0.0/t.tar.gz"


@pytest.mark.usefixtures("fake_cache")
def test_lookup_sends_account_token(monkeypatch: pytest.MonkeyPatch) -> None:
    # the registry counts downloads per account (any logged in account, not
    # only one that may publish private packages)
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: "tok")
    http_client = _install_fake_http(monkeypatch, [_redirect("mirror-a")])

    next(RegistryFileMirrorIterator(DOWNLOAD_URL))

    assert http_client.requests[0][2]["headers"] == {"Authorization": "Bearer tok"}


@pytest.mark.usefixtures("fake_cache")
def test_lookup_without_token_is_anonymous(monkeypatch: pytest.MonkeyPatch) -> None:
    http_client = _install_fake_http(monkeypatch, [_redirect("mirror-a")])

    next(RegistryFileMirrorIterator(DOWNLOAD_URL))

    assert http_client.requests[0][2]["headers"] == {}


@pytest.mark.parametrize(
    "refusal",
    [
        _FakeResponse(400, {"Content-Type": "text/plain"}, "Invalid token"),
        _FakeResponse(503, {}, json.dumps({"message": "unavailable"})),
        _retries_exhausted(),
    ],
)
@pytest.mark.usefixtures("fake_cache")
def test_refused_token_retries_anonymously(
    monkeypatch: pytest.MonkeyPatch, refusal: Union[_FakeResponse, Exception]
) -> None:
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: "tok")
    http_client = _install_fake_http(monkeypatch, [refusal, _redirect("mirror-a")])

    url, _ = next(RegistryFileMirrorIterator(DOWNLOAD_URL))

    assert url == "https://mirror-a.example.com/tool.tar.gz"
    assert [r[2]["headers"] for r in http_client.requests] == [
        {"Authorization": "Bearer tok"},
        {},
    ]
    if isinstance(refusal, _FakeResponse):
        assert refusal.closed


def test_anonymous_request_is_not_repeated() -> None:
    calls = []

    def send(headers: Dict[str, str]) -> _FakeResponse:
        calls.append(headers)
        return _FakeResponse(400, {}, "Bad request")

    assert send_with_registry_token(send).status_code == 400
    assert calls == [{}]


def test_connection_error_with_token_is_not_repeated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: "tok")
    calls = []

    def send(headers: Dict[str, str]) -> _FakeResponse:
        calls.append(headers)
        raise HTTPClientError("Could not connect")

    with pytest.raises(HTTPClientError):
        send_with_registry_token(send)
    assert len(calls) == 1


@pytest.mark.parametrize("exc", [AccountNotAuthorized(), AccountServiceUnavailable()])
def test_no_token_when_account_unavailable(
    monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    def fail(_self: AccountClient) -> str:
        raise exc

    monkeypatch.setattr(AccountClient, "fetch_authentication_token", fail)
    assert fetch_registry_token() is None


@pytest.mark.parametrize(
    "url,expected",
    [
        (DOWNLOAD_URL, True),
        (DOWNLOAD_URL.replace("registry.", "registry.nm1."), True),
        # the former hosts, still found in users' projects
        (
            DOWNLOAD_URL.replace("registry.piolabs.com", "registry.nm1.platformio.org"),
            True,
        ),
        (
            DOWNLOAD_URL.replace("registry.piolabs.com", "registry.platformio.org"),
            True,
        ),
        (DOWNLOAD_URL.replace("https:", "http:"), False),
        ("https://dl.registry.piolabs.com/other/t.tar.gz", False),
        ("https://dl.piolabs.com/download/o/tool/t/1.0.0/t.tar.gz", False),
        ("https://example.com/download/t.tar.gz", False),
    ],
)
def test_is_registry_download_url(url: str, expected: bool) -> None:
    assert is_registry_download_url(url) is expected


def test_link_cache_valid() -> None:
    now = int(time.time())
    assert link_cache_valid("https://dl.example.com/t.tar.gz") == "1h"
    assert link_cache_valid("https://dl.example.com/t.tar.gz?expires=soon") == "1h"
    # a signed link: until it expires, less a margin
    valid = link_cache_valid(
        "https://dl.example.com/t.tar.gz?md5=abc&expires=%d" % (now + 7200)
    )
    assert valid.endswith("s")
    assert 7200 - 300 - 5 <= int(valid[:-1]) <= 7200 - 300
    assert link_cache_valid("https://x/t.tar.gz?md5=a&expires=%d" % (now + 60)) is None


def test_expiring_link_is_not_cached(
    fake_cache: Type[_FakeContentCache], monkeypatch: pytest.MonkeyPatch
) -> None:
    expires = int(time.time()) + 60
    location = "https://mirror-a.example.com/t.tar.gz?md5=a&expires=%d" % expires
    _install_fake_http(monkeypatch, [_redirect("mirror-a", location)])

    next(RegistryFileMirrorIterator(DOWNLOAD_URL))

    assert not fake_cache._store


def test_signed_link_is_cached_until_it_expires(
    fake_cache: Type[_FakeContentCache], monkeypatch: pytest.MonkeyPatch
) -> None:
    expires = int(time.time()) + 7200
    location = "https://mirror-a.example.com/t.tar.gz?md5=a&expires=%d" % expires
    _install_fake_http(monkeypatch, [_redirect("mirror-a", location)])

    next(RegistryFileMirrorIterator(DOWNLOAD_URL))

    (valid,) = fake_cache._valid.values()
    assert valid == link_cache_valid(location)


def test_renew_asks_again_for_the_same_mirror_once(
    fake_cache: Type[_FakeContentCache], monkeypatch: pytest.MonkeyPatch
) -> None:
    # a mirror answered 403 (an expired link): drop the cached lookup and
    # ask again without bypassing that mirror; a second 403 bypasses it
    http_client = _install_fake_http(
        monkeypatch,
        [_redirect("mirror-a"), _redirect("mirror-a"), _redirect("mirror-b")],
    )
    iterator = RegistryFileMirrorIterator(DOWNLOAD_URL)
    next(iterator)

    assert iterator.renew()
    assert not fake_cache._store
    assert next(iterator)[0] == "https://mirror-a.example.com/tool.tar.gz"
    assert http_client.requests[1][2]["params"] is None

    assert not iterator.renew()
    assert next(iterator)[0] == "https://mirror-b.example.com/tool.tar.gz"
    assert http_client.requests[2][2]["params"] == {"bypass": "mirror-a"}


def test_renew_before_any_lookup() -> None:
    assert not RegistryFileMirrorIterator(DOWNLOAD_URL).renew()


@pytest.mark.parametrize("token", [None, "tok"])
@pytest.mark.usefixtures("fake_cache")
def test_client_id_header_with_telemetry(
    monkeypatch: pytest.MonkeyPatch, token: Optional[str]
) -> None:
    monkeypatch.setenv("PLATFORMIO_SETTING_ENABLE_TELEMETRY", "yes")
    monkeypatch.setattr(mirror.app, "get_cid", lambda: "cid-1")
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: token)
    http_client = _install_fake_http(monkeypatch, [_redirect("mirror-a")])

    next(RegistryFileMirrorIterator(DOWNLOAD_URL))

    expected = {"X-PIO-Client-ID": "cid-1"}
    if token:
        expected["Authorization"] = "Bearer tok"
    assert http_client.requests[0][2]["headers"] == expected


@pytest.mark.usefixtures("fake_cache")
def test_client_id_header_stays_on_anonymous_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PLATFORMIO_SETTING_ENABLE_TELEMETRY", "yes")
    monkeypatch.setattr(mirror.app, "get_cid", lambda: "cid-1")
    monkeypatch.setattr(mirror, "fetch_registry_token", lambda: "tok")
    http_client = _install_fake_http(
        monkeypatch,
        [_FakeResponse(400, {"Content-Type": "text/plain"}, "bad"), _redirect("a")],
    )

    next(RegistryFileMirrorIterator(DOWNLOAD_URL))

    assert [r[2]["headers"] for r in http_client.requests] == [
        {"X-PIO-Client-ID": "cid-1", "Authorization": "Bearer tok"},
        {"X-PIO-Client-ID": "cid-1"},
    ]


def test_no_client_id_header_without_telemetry() -> None:
    assert not mirror.get_client_id_headers()
