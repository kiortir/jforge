import builtins

import pytest

httpx = pytest.importorskip("httpx")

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
    channel: str | None = "release",
) -> TemplateVariable:
    return TemplateVariable(
        name=name, type="maven", artifact=artifact, repo=repo, channel=channel
    )


def _mock_transport(calls: list[httpx.Request], body: str, status_code: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status_code, text=body)

    return httpx.MockTransport(handler)


def test_release_channel_resolved():
    calls: list[httpx.Request] = []
    spec = _maven_spec(channel="release")
    result = resolve_maven([spec], {"group_id": "a.b"}, transport=_mock_transport(calls, METADATA_XML))
    assert result == {"group_id": "a.b", "spring_web": "3.4.0"}
    assert [str(request.url) for request in calls] == [METADATA_URL]


def test_latest_channel_resolved():
    calls: list[httpx.Request] = []
    spec = _maven_spec(channel="latest")
    result = resolve_maven([spec], {}, transport=_mock_transport(calls, METADATA_XML))
    assert result == {"spring_web": "3.4.1"}
    assert [str(request.url) for request in calls] == [METADATA_URL]


def test_preset_skips_fetch():
    calls: list[httpx.Request] = []
    spec = _maven_spec()
    result = resolve_maven(
        [spec], {"spring_web": "1.2.3"}, transport=_mock_transport(calls, METADATA_XML)
    )
    assert result == {"spring_web": "1.2.3"}
    assert calls == []


def test_snapshot_unsupported():
    calls: list[httpx.Request] = []
    spec = _maven_spec(channel="snapshot")
    with pytest.raises(
        MavenResolutionException, match="Канал 'snapshot' пока не поддерживается"
    ):
        resolve_maven([spec], {}, transport=_mock_transport(calls, METADATA_XML))
    assert calls == []


def test_http_error_raises():
    calls: list[httpx.Request] = []
    spec = _maven_spec()
    with pytest.raises(MavenResolutionException, match="spring_web"):
        resolve_maven([spec], {}, transport=_mock_transport(calls, METADATA_XML, status_code=404))


def test_bad_xml_raises():
    calls: list[httpx.Request] = []
    spec = _maven_spec()
    with pytest.raises(MavenResolutionException):
        resolve_maven([spec], {}, transport=_mock_transport(calls, "<metadata><unclosed>"))


def test_network_failure_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    spec = _maven_spec()
    with pytest.raises(MavenResolutionException):
        resolve_maven([spec], {}, transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "repo",
    ["not a url", "https://repo.invalid:port"],
    ids=["no_scheme", "invalid_port"],
)
def test_malformed_repo_url_raises(repo):
    spec = _maven_spec(repo=repo)
    with pytest.raises(MavenResolutionException, match="spring_web"):
        resolve_maven(
            [spec],
            {},
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, text=METADATA_XML)
            ),
        )


def test_missing_version_in_metadata_raises():
    calls: list[httpx.Request] = []
    body = "<metadata><versioning><versions><version>1.0.0</version></versions></versioning></metadata>"
    spec = _maven_spec(channel="release")
    with pytest.raises(MavenResolutionException):
        resolve_maven([spec], {}, transport=_mock_transport(calls, body))


def test_missing_extra_raises(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "httpx":
            raise ImportError(name)
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    spec = _maven_spec()
    with pytest.raises(MavenExtraMissingException, match="uv add jforge"):
        resolve_maven(
            [spec], {}, transport=httpx.MockTransport(lambda request: httpx.Response(200, text=METADATA_XML))
        )

def test_list_values_pass_through_and_pins_still_skip_fetch():
    values = {"services": ["a"], "pinned": "1.0"}
    resolved = resolve_maven([], values, transport=None)
    assert resolved == values
