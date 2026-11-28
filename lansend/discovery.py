"""Penemuan perangkat LANSend memakai UDP broadcast pada jaringan lokal."""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
from dataclasses import dataclass

from lansend import __version__
from lansend.device_identity import DeviceIdentity
from lansend.protocol import MAX_MESSAGE_BYTES, ProtocolError, deserialize_message, serialize_message

DISCOVERY_PORT = 45870
DISCOVERY_TIMEOUT = 3.0
_MAX_SCAN_TIMEOUT = 60.0


class DiscoveryError(ValueError):
    """Data discovery tidak valid atau pengaturan scan keliru."""


@dataclass(frozen=True)
class DiscoveredDevice:
    device_id: str
    device_name: str
    address: str
    platform: str
    lansend_version: str


def make_discovery_request(identity: DeviceIdentity) -> dict[str, str]:
    """Buat pesan pencarian perangkat yang dapat diuji tanpa socket."""
    return {
        "type": "discover",
        "device_id": identity.device_id,
        "device_name": identity.device_name,
        "lansend_version": __version__,
    }


def make_discovery_response(identity: DeviceIdentity) -> dict[str, str]:
    """Buat balasan discovery berisi identitas dan sistem operasi."""
    return {
        "type": "device",
        "device_id": identity.device_id,
        "device_name": identity.device_name,
        "platform": socket_platform_name(),
        "lansend_version": __version__,
    }


def socket_platform_name() -> str:
    """Kembalikan nama OS secara ringkas untuk ditampilkan di daftar perangkat."""
    import platform

    return platform.system() or "Unknown"


def parse_discovery_response(
    payload: bytes | str, address: str | tuple[str, int]
) -> DiscoveredDevice:
    """Validasi balasan dan gabungkan dengan alamat IP asal paket."""
    try:
        message = deserialize_message(payload)
    except ProtocolError as exc:
        raise DiscoveryError("Balasan discovery tidak valid.") from exc
    if message["type"] != "device":
        raise DiscoveryError("Pesan bukan balasan discovery perangkat.")

    source = address[0] if isinstance(address, tuple) and address else address
    if not isinstance(source, str):
        raise DiscoveryError("Alamat perangkat tidak valid.")
    try:
        ip_address = str(ipaddress.ip_address(source))
    except ValueError as exc:
        raise DiscoveryError("Alamat perangkat bukan alamat IP yang valid.") from exc

    return DiscoveredDevice(
        device_id=message["device_id"],
        device_name=message["device_name"],
        address=ip_address,
        platform=message["platform"],
        lansend_version=message["lansend_version"],
    )


def discover_devices(
    identity: DeviceIdentity,
    *,
    timeout: float = DISCOVERY_TIMEOUT,
    port: int = DISCOVERY_PORT,
) -> list[DiscoveredDevice]:
    """Kirim broadcast IPv4 lokal dan kumpulkan balasan selama timeout."""
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise DiscoveryError("Timeout harus berupa angka.")
    if not 0 < timeout <= _MAX_SCAN_TIMEOUT:
        raise DiscoveryError(f"Timeout harus lebih dari 0 dan paling lama {_MAX_SCAN_TIMEOUT:g} detik.")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise DiscoveryError("Port discovery harus berada di antara 1 dan 65535.")

    request = serialize_message(make_discovery_request(identity))
    devices: dict[str, DiscoveredDevice] = {}
    deadline = time.monotonic() + timeout

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        udp.bind(("", 0))
        udp.sendto(request, ("255.255.255.255", port))

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            udp.settimeout(remaining)
            try:
                payload, address = udp.recvfrom(MAX_MESSAGE_BYTES + 1)
            except socket.timeout:
                break
            try:
                device = parse_discovery_response(payload, address)
            except DiscoveryError:
                continue
            if device.device_id != identity.device_id:
                devices.setdefault(device.device_id, device)

    return list(devices.values())


def serve_discovery(
    identity: DeviceIdentity,
    stop_event: threading.Event,
    *,
    host: str = "0.0.0.0",
    port: int = DISCOVERY_PORT,
) -> None:
    """Dengarkan permintaan discovery hingga stop_event diaktifkan."""
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise DiscoveryError("Port discovery harus berada di antara 1 dan 65535.")
    response = serialize_message(make_discovery_response(identity))

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.bind((host, port))
        udp.settimeout(0.25)
        while not stop_event.is_set():
            try:
                payload, address = udp.recvfrom(MAX_MESSAGE_BYTES + 1)
            except socket.timeout:
                continue
            except OSError:
                if stop_event.is_set():
                    break
                raise

            try:
                message = deserialize_message(payload)
            except ProtocolError:
                continue
            if message["type"] != "discover" or message["device_id"] == identity.device_id:
                continue
            udp.sendto(response, address)
