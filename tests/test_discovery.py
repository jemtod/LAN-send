import pytest

from lansend.device_identity import DeviceIdentity
from lansend.discovery import (
    DiscoveryError,
    make_discovery_request,
    make_discovery_response,
    parse_discovery_response,
)
from lansend.protocol import serialize_message


def test_discovery_request_contains_device_identity():
    identity = DeviceIdentity("device-123", "Laptop Jama")

    request = make_discovery_request(identity)

    assert request["type"] == "discover"
    assert request["device_id"] == identity.device_id
    assert request["device_name"] == identity.device_name
    assert request["lansend_version"]


def test_discovery_response_parses_platform_and_source_ip():
    identity = DeviceIdentity("device-456", "PC kamar")
    response = make_discovery_response(identity)

    device = parse_discovery_response(serialize_message(response), ("192.168.1.22", 45870))

    assert device.device_id == "device-456"
    assert device.device_name == "PC kamar"
    assert device.address == "192.168.1.22"
    assert device.platform
    assert device.lansend_version == response["lansend_version"]


def test_parser_rejects_other_message_types():
    with pytest.raises(DiscoveryError, match="bukan balasan"):
        parse_discovery_response(
            serialize_message(make_discovery_request(DeviceIdentity("id", "Laptop"))),
            "192.168.1.5",
        )


def test_parser_rejects_malformed_packet_and_address():
    with pytest.raises(DiscoveryError, match="tidak valid"):
        parse_discovery_response(b"not json", "192.168.1.5")

    response = make_discovery_response(DeviceIdentity("device-456", "PC kamar"))
    with pytest.raises(DiscoveryError, match="alamat IP"):
        parse_discovery_response(serialize_message(response), "laptop.local")
