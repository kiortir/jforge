"""JSON-over-stdio protocol between the jforge host and plugin workers.

The host encodes one operation request with :func:`encode_request`, feeds
it to the worker's stdin (see the self-contained ``worker.py`` sibling)
and decodes the single response line from the worker's stdout with
:func:`decode_response`. Malformed responses raise
:class:`PluginProtocolException` instead of leaking pydantic errors.
"""

from typing import Literal

from pydantic import BaseModel, ValidationError

from jforge.exceptions.plugins import PluginProtocolException

PROTOCOL_VERSION = 1

PluginOp = Literal["compute", "before_render", "after_generate"]


class OpRequest(BaseModel):
    """One operation request sent to a plugin worker over stdin."""

    protocol_version: int
    op: PluginOp
    name: str
    payload: dict[str, str | list[str]]


class OpResponse(BaseModel):
    """One operation response read from a plugin worker's stdout."""

    ok: bool
    result: dict[str, str] | None = None
    error: str | None = None


def encode_request(request: OpRequest) -> str:
    """Serialize a request to the one-line JSON a worker reads from stdin."""
    return request.model_dump_json()


def decode_response(raw: str) -> OpResponse:
    """Strictly decode one worker stdout line.

    Malformed JSON or a shape mismatch raises
    :class:`PluginProtocolException` with the underlying reason attached.
    """
    try:
        return OpResponse.model_validate_json(raw, strict=True)
    except ValidationError as error:
        raise PluginProtocolException(f"Некорректный ответ воркера: {error}") from error
