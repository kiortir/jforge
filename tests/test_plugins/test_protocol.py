import json

import pytest

from jforge.exceptions.plugins import PluginProtocolException
from jforge.plugins.protocol import (
    PROTOCOL_VERSION,
    OpRequest,
    OpResponse,
    decode_response,
    encode_request,
)


def test_request_roundtrip():
    assert PROTOCOL_VERSION == 1

    request = OpRequest(
        protocol_version=PROTOCOL_VERSION,
        op="compute",
        name="vars",
        payload={"greeting": "hello"},
    )

    encoded = encode_request(request)

    assert "\n" not in encoded
    assert json.loads(encoded) == {
        "protocol_version": 1,
        "op": "compute",
        "name": "vars",
        "payload": {"greeting": "hello"},
    }

    response = decode_response('{"ok": true, "result": {"a": "1"}}')
    assert response == OpResponse(ok=True, result={"a": "1"}, error=None)

    failure = decode_response('{"ok": false, "error": "взрыв"}')
    assert failure == OpResponse(ok=False, result=None, error="взрыв")

    bare_success = decode_response('{"ok": true}')
    assert bare_success == OpResponse(ok=True, result=None, error=None)


def test_bad_json_raises():
    with pytest.raises(PluginProtocolException):
        decode_response("not json")

    with pytest.raises(PluginProtocolException):
        decode_response('{"unknown": 1}')

    with pytest.raises(PluginProtocolException):
        decode_response('{"ok": "yes"}')

    with pytest.raises(PluginProtocolException):
        decode_response('{"ok": true, "result": {"a": 1}}')

def test_encode_request_with_list_payload_serializes_json_array():
    request = OpRequest(
        protocol_version=PROTOCOL_VERSION,
        op="compute",
        name="p",
        payload={"required_services": ["a", "b"]},
    )
    assert json.loads(encode_request(request))["payload"] == {
        "required_services": ["a", "b"]
    }


def test_decode_response_rejects_list_in_result():
    with pytest.raises(PluginProtocolException):
        decode_response('{"ok": true, "result": {"x": ["a"]}}')
