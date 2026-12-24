"""Resolution of maven artifact versions for typed template variables.

Maven variables declare a ``groupId:artifactId`` coordinate and a repository
URL. The version is resolved from the repository's ``maven-metadata.xml``
according to the declared ``channel`` and added to the collected values.
httpx is optional: it is imported lazily so the package works without the
``maven`` extra until a fetch is actually required.
"""

import types
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from typing import TYPE_CHECKING

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import (
    MavenExtraMissingException,
    MavenResolutionException,
)
from jforge.template.types import TemplateValues
from jforge.logger import logger

if TYPE_CHECKING:
    import httpx

__all__ = ["resolve_maven"]

_TIMEOUT_SECONDS = 10.0

_CHANNEL_TAGS = {"release": "release", "latest": "latest"}


def resolve_maven(
    specs: Sequence[TemplateVariable],
    values: TemplateValues,
    transport: "httpx.BaseTransport | None" = None,
) -> TemplateValues:
    """Resolve maven variables and return ``values`` extended with them.

    A maven spec whose ``name`` is already present in ``values`` counts as a
    preset: its value is kept and no fetch is performed.

    :raises MavenExtraMissingException: if the httpx package is not installed.
    :raises MavenResolutionException: if the declared channel is unsupported,
        or the metadata cannot be fetched or parsed, or does not yield a
        version for the declared channel.
    """
    resolved = dict(values)
    pending = [
        spec for spec in specs if spec.type == "maven" and spec.name not in resolved
    ]
    if not pending:
        return resolved

    httpx_module = _load_httpx()
    with httpx_module.Client(timeout=_TIMEOUT_SECONDS, transport=transport) as client:
        for spec in pending:
            _check_channel(spec)
            group, artifact_id = _split_coordinate(spec)
            url = _metadata_url(spec.repo, group, artifact_id)
            root = _fetch_metadata(httpx_module, client, spec.name, url)
            resolved[spec.name] = _version_for_channel(spec, root)
    return resolved


def _load_httpx() -> types.ModuleType:
    """Import httpx lazily to keep it an optional dependency.

    :raises MavenExtraMissingException: if the httpx package is not installed.
    """
    try:
        import httpx
    except ImportError as exc:
        raise MavenExtraMissingException(
            "Установите extra: uv add jforge[maven]"
        ) from exc
    return httpx


def _check_channel(spec: TemplateVariable) -> None:
    """Reject unsupported or missing channels before any network activity.

    :raises MavenResolutionException: if the channel is 'snapshot' or not set.
    """
    if spec.channel == "snapshot":
        raise MavenResolutionException("Канал 'snapshot' пока не поддерживается")
    if spec.channel not in _CHANNEL_TAGS:
        raise MavenResolutionException(
            f"Для переменной '{spec.name}' с type=maven не указан channel"
        )


def _split_coordinate(spec: TemplateVariable) -> tuple[str, str]:
    """Split a ``groupId:artifactId`` coordinate into its two parts.

    The manifest validator guarantees ``artifact`` is set for maven variables.

    :raises MavenResolutionException: if the coordinate is malformed.
    """
    parts = spec.artifact.split(":")
    if len(parts) != 2 or not all(parts):
        raise MavenResolutionException(
            f"Некорректный artifact у переменной '{spec.name}': "
            "ожидается формат 'groupId:artifactId'"
        )
    return parts[0], parts[1]


def _metadata_url(repo: str, group: str, artifact_id: str) -> str:
    """Build the repository URL of the ``maven-metadata.xml`` document."""
    return f"{repo.rstrip('/')}/{group.replace('.', '/')}/{artifact_id}/maven-metadata.xml"


def _fetch_metadata(
    httpx_module: types.ModuleType,
    client: "httpx.Client",
    name: str,
    url: str,
) -> ET.Element:
    """GET the metadata document and parse it.

    :raises MavenResolutionException: on URL construction errors, network
        errors, non-200 responses, or XML that cannot be parsed.
    """
    try:
        logger.info("Получение maven-metadata.xml: {}", url)
        response = client.get(url)
        response.raise_for_status()
        return ET.fromstring(response.text)
    except (
        httpx_module.HTTPError,
        httpx_module.InvalidURL,
        ValueError,
    ) as exc:
        raise MavenResolutionException(
            f"Не удалось загрузить maven-metadata.xml для переменной '{name}' "
            f"с {url}: {exc}"
        ) from exc
    except ET.ParseError as exc:
        raise MavenResolutionException(
            f"Некорректный XML в maven-metadata.xml для переменной '{name}' "
            f"с {url}: {exc}"
        ) from exc


def _version_for_channel(spec: TemplateVariable, root: ET.Element) -> str:
    """Extract the declared channel's version from parsed metadata.

    The channel is validated by ``_check_channel`` before the fetch, so only
    ``release`` and ``latest`` reach this point.

    :raises MavenResolutionException: if the metadata does not contain the
        channel's version.
    """
    tag = _CHANNEL_TAGS[spec.channel]
    version = root.findtext(f"versioning/{tag}")
    if not version:
        raise MavenResolutionException(
            f"В maven-metadata.xml для '{spec.artifact}' нет версии в <{tag}> "
            f"(переменная '{spec.name}')"
        )
    return version
