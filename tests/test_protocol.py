import json

import pytest

from lansend.protocol import (
    ProtocolError,
    deserialize_message,
    safe_filename,
    serialize_message,
)


def test_json_message_round_trip():
    message = {
        "type": "offer",
        "filename": "catatan.txt",
        "size_bytes": 18,
        "sha256": "a" * 64,
        "sender_name": "Laptop Jama",
    }

    assert deserialize_message(serialize_message(message)) == message


@pytest.mark.parametrize(
    "message",
    [
        {"type": "discover", "device_id": "id-1", "device_name": "Laptop"},
        {"type": "offer", "filename": "a.txt", "size_bytes": -1, "sha256": "a" * 64},
        {"type": "offer", "filename": "a.txt", "size_bytes": True, "sha256": "a" * 64},
        {"type": "offer", "filename": "a.txt", "size_bytes": 1, "sha256": "xyz"},
        {"type": "device", "device_id": "id", "device_name": "PC", "platform": "Linux", "lansend_version": "0.1", "transfer_port": 0},
        {"type": "accept", "unexpected": "field"},
    ],
)
def test_invalid_message_cannot_be_serialized(message):
    with pytest.raises(ProtocolError):
        serialize_message(message)


def test_deserializer_rejects_bad_json_and_non_object_json():
    with pytest.raises(ProtocolError):
        deserialize_message(b"{broken json")
    with pytest.raises(ProtocolError):
        deserialize_message(json.dumps(["not", "an", "object"]))


@pytest.mark.parametrize(
    ("incoming", "expected"),
    [
        ("../../rahasia.txt", "rahasia.txt"),
        (r"C:\\Users\\Jama\\file.txt", "file.txt"),
        ("normal name.pdf", "normal name.pdf"),
    ],
)
def test_safe_filename_keeps_basename_only(incoming, expected):
    assert safe_filename(incoming) == expected


@pytest.mark.parametrize(
    "incoming",
    ["", ".", "..", "bad\x00name", "CON.txt", "n" * 256],
)
def test_safe_filename_rejects_invalid_names(incoming):
    with pytest.raises(ProtocolError):
        safe_filename(incoming)
