import builtins
import threading
from collections.abc import Callable, Mapping, Sequence
from types import ModuleType
from typing import Literal

import pytest

pytest.importorskip("httpx")

import httpx

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import (
    MavenExtraMissingException,
    MavenResolutionException,
)
from jforge.template.maven import resolve_maven

REPO = "https://repo1.maven.org/maven2"

METADATA_XML = """<?xml version="1.0" encoding="UTF-8"?>
<metadata>
  <groupId>org.springframework.boot</groupId>
  <artifactId>spring-boot-starter-web</artifactId>
  <versioning>
    <latest>3.4.1</latest>
    <release>3.4.0</release>
  </versioning>
</metadata>
"""

METADATA_URL = (
    "https://repo1.maven.org/maven2/org/springframework/boot/"
    "spring-boot-starter-web/maven-metadata.xml"
)


def _maven_spec(
    name: str = "spring_web",
    artifact: str = "org.springframework.boot:spring-boot-starter-web",
    repo: str = REPO,
    channel: Literal["release", "latest", "snapshot"] | None = "release",
) -> TemplateVariable:
    return TemplateVariable(name=name, type="maven", artifact=artifact, repo=repo, channel=channel)


def _mock_transport(
    calls: list[httpx.Request], body: str, status_code: int = 200
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status_code, text=body)

    return httpx.MockTransport(handler)


def test_release_channel_resolved() -> None:
    calls: list[httpx.Request] = []
    spec = _maven_spec(channel="release")
    result = resolve_maven(
        [spec], {"group_id": "a.b"}, transport=_mock_transport(calls, METADATA_XML)
    )
    assert result == {"group_id": "a.b", "spring_web": "3.4.0"}
    assert [str(request.url) for request in calls] == [METADATA_URL]


def test_latest_channel_resolved() -> None:
    calls: list[httpx.Request] = []
    spec = _maven_spec(channel="latest")
    result = resolve_maven([spec], {}, transport=_mock_transport(calls, METADATA_XML))
    assert result == {"spring_web": "3.4.1"}
    assert [str(request.url) for request in calls] == [METADATA_URL]


def test_preset_skips_fetch() -> None:
    calls: list[httpx.Request] = []
    spec = _maven_spec()
    result = resolve_maven(
        [spec], {"spring_web": "1.2.3"}, transport=_mock_transport(calls, METADATA_XML)
    )
    assert result == {"spring_web": "1.2.3"}
    assert calls == []


def test_snapshot_unsupported() -> None:
    calls: list[httpx.Request] = []
    spec = _maven_spec(channel="snapshot")
    with pytest.raises(MavenResolutionException, match="Канал 'snapshot' пока не поддерживается"):
        resolve_maven([spec], {}, transport=_mock_transport(calls, METADATA_XML))
    assert calls == []


def test_http_error_raises() -> None:
    calls: list[httpx.Request] = []
    spec = _maven_spec()
    with pytest.raises(MavenResolutionException, match="spring_web"):
        resolve_maven([spec], {}, transport=_mock_transport(calls, METADATA_XML, status_code=404))


def test_bad_xml_raises() -> None:
    calls: list[httpx.Request] = []
    spec = _maven_spec()
    with pytest.raises(MavenResolutionException):
        resolve_maven([spec], {}, transport=_mock_transport(calls, "<metadata><unclosed>"))


def test_network_failure_raises() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    spec = _maven_spec()
    with pytest.raises(MavenResolutionException):
        resolve_maven([spec], {}, transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "repo",
    ["not a url", "https://repo.invalid:port"],
    ids=["no_scheme", "invalid_port"],
)
def test_malformed_repo_url_raises(repo: str) -> None:
    spec = _maven_spec(repo=repo)
    with pytest.raises(MavenResolutionException, match="spring_web"):
        resolve_maven(
            [spec],
            {},
            transport=httpx.MockTransport(lambda _request: httpx.Response(200, text=METADATA_XML)),
        )


def test_missing_version_in_metadata_raises() -> None:
    calls: list[httpx.Request] = []
    body = "<metadata><versioning><versions><version>1.0.0</version></versions></versioning></metadata>"
    spec = _maven_spec(channel="release")
    with pytest.raises(MavenResolutionException):
        resolve_maven([spec], {}, transport=_mock_transport(calls, body))


def test_concurrent_fetches_overlap() -> None:
    barrier = threading.Barrier(2, timeout=5.0)

    def handler(_request: httpx.Request) -> httpx.Response:
        # Both handlers must be in flight at the same time to pass the
        # barrier; sequential execution would break it.
        barrier.wait()
        return httpx.Response(200, text=METADATA_XML)

    specs = [
        _maven_spec(name="first", artifact="g:first"),
        _maven_spec(name="second", artifact="g:second"),
    ]
    result = resolve_maven(specs, {}, transport=httpx.MockTransport(handler))
    assert result == {"first": "3.4.0", "second": "3.4.0"}


def test_invalid_batch_makes_no_requests() -> None:
    calls: list[httpx.Request] = []
    specs = [
        _maven_spec(name="ok", artifact="g:ok"),
        _maven_spec(name="bad", artifact="g:bad", channel="snapshot"),
    ]
    with pytest.raises(MavenResolutionException, match="snapshot"):
        resolve_maven(specs, {}, transport=_mock_transport(calls, METADATA_XML))
    assert calls == []


def test_error_precedence_follows_spec_order() -> None:
    calls: list[httpx.Request] = []
    specs = [
        _maven_spec(name="first", artifact="g:first"),
        _maven_spec(name="second", artifact="g:second"),
    ]
    with pytest.raises(MavenResolutionException, match="first"):
        resolve_maven(specs, {}, transport=_mock_transport(calls, METADATA_XML, status_code=404))


def test_missing_extra_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import: Callable[..., ModuleType] = builtins.__import__

    def fake_import(
        name: str,
        globals_: dict[str, object] | None = None,
        locals_: Mapping[str, object] | None = None,
        fromlist: Sequence[str] = (),
        level: int = 0,
    ) -> ModuleType:
        if name == "httpx":
            raise ImportError(name)
        return real_import(name, globals_, locals_, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    spec = _maven_spec()
    with pytest.raises(MavenExtraMissingException, match="uv add jforge"):
        resolve_maven(
            [spec],
            {},
            transport=httpx.MockTransport(lambda _request: httpx.Response(200, text=METADATA_XML)),
        )


def test_list_values_pass_through_and_pins_still_skip_fetch() -> None:
    values = {"services": ["a"], "pinned": "1.0"}
    resolved = resolve_maven([], values, transport=None)
    assert resolved == values
