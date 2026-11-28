"""Penemuan perangkat LANSend memakai UDP broadcast pada jaringan lokal."""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any

from lansend import __version__
from lansend.device_identity import DeviceIdentity
from lansend.protocol import MAX_MESSAGE_BYTES, ProtocolError, deserialize_message, serialize_message

DISCOVERY_PORT = 45870
DEFAULT_TRANSFER_PORT = 45871
DISCOVERY_TIMEOUT = 3.0
_MAX_SCAN_TIMEOUT = 60.0
ZEROCONF_SERVICE_TYPE = "_lansend._tcp.local."


class DiscoveryError(ValueError):
    """Data discovery tidak valid atau pengaturan scan keliru."""


class DiscoveryUnavailable(DiscoveryError):
    """Backend discovery opsional tidak tersedia di environment ini."""


@dataclass(frozen=True)
class DiscoveredDevice:
    device_id: str
    device_name: str
    address: str
    platform: str
    lansend_version: str
    port: int = DEFAULT_TRANSFER_PORT


def make_discovery_request(identity: DeviceIdentity) -> dict[str, str]:
    """Buat pesan pencarian perangkat yang dapat diuji tanpa socket."""
    return {
        "type": "discover",
        "device_id": identity.device_id,
        "device_name": identity.device_name,
        "lansend_version": __version__,
    }


def make_discovery_response(
    identity: DeviceIdentity, transfer_port: int = DEFAULT_TRANSFER_PORT
) -> dict[str, str | int]:
    """Buat balasan discovery berisi identitas dan sistem operasi."""
    _validate_port(transfer_port)
    return {
        "type": "device",
        "device_id": identity.device_id,
        "device_name": identity.device_name,
        "platform": socket_platform_name(),
        "lansend_version": __version__,
        "transfer_port": transfer_port,
    }


def socket_platform_name() -> str:
    """Kembalikan nama OS secara ringkas untuk ditampilkan di daftar perangkat."""
    import platform

    return platform.system() or "Unknown"


def _validate_port(port: int) -> None:
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise DiscoveryError("Port discovery/transfer harus berada di antara 1 dan 65535.")


def zeroconf_available() -> bool:
    """Periksa apakah backend Zeroconf opsional dapat diimpor."""
    try:
        import zeroconf  # noqa: F401
    except ImportError:
        return False
    return True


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
        port=int(message.get("transfer_port", DEFAULT_TRANSFER_PORT)),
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
    transfer_port: int = DEFAULT_TRANSFER_PORT,
) -> None:
    """Dengarkan permintaan discovery hingga stop_event diaktifkan."""
    _validate_port(port)
    response = serialize_message(make_discovery_response(identity, transfer_port))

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


def make_zeroconf_service_name(identity: DeviceIdentity) -> str:
    """Buat nama instance mDNS yang stabil dan unik untuk device ini."""
    return f"LANSend-{identity.device_id}.{ZEROCONF_SERVICE_TYPE}"


def make_zeroconf_properties(
    identity: DeviceIdentity, transfer_port: int = DEFAULT_TRANSFER_PORT
) -> dict[bytes, bytes]:
    """Buat TXT record mDNS dari metadata discovery yang sama dengan UDP."""
    _validate_port(transfer_port)
    return {
        b"device_id": identity.device_id.encode("utf-8"),
        b"device_name": identity.device_name.encode("utf-8"),
        b"platform": socket_platform_name().encode("utf-8"),
        b"lansend_version": __version__.encode("utf-8"),
        b"transfer_port": str(transfer_port).encode("ascii"),
    }


def parse_zeroconf_properties(
    properties: dict[Any, Any], address: str, port: int
) -> DiscoveredDevice:
    """Validasi TXT record dan alamat service Zeroconf."""
    def text(key: str) -> str:
        value = properties.get(key, properties.get(key.encode("utf-8")))
        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="strict")
        if not isinstance(value, str) or not value.strip():
            raise DiscoveryError(f"Property Zeroconf {key} tidak valid.")
        return value

    try:
        advertised_port = int(text("transfer_port")) if "transfer_port" in properties or b"transfer_port" in properties else port
    except (TypeError, ValueError) as exc:
        raise DiscoveryError("Port service Zeroconf tidak valid.") from exc
    _validate_port(advertised_port)
    message = {
        "type": "device",
        "device_id": text("device_id"),
        "device_name": text("device_name"),
        "platform": text("platform"),
        "lansend_version": text("lansend_version"),
        "transfer_port": advertised_port,
    }
    return parse_discovery_response(serialize_message(message), address)


def _local_ipv4_addresses() -> list[bytes]:
    """Cari alamat IPv4 lokal tanpa menghubungi internet."""
    addresses: list[bytes] = []
    try:
        host = socket.gethostname()
        for entry in socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM):
            address = entry[4][0]
            packed = socket.inet_aton(address)
            if packed not in addresses:
                addresses.append(packed)
    except OSError:
        pass
    return addresses or [socket.inet_aton("127.0.0.1")]


def serve_zeroconf(
    identity: DeviceIdentity,
    stop_event: threading.Event,
    *,
    transfer_port: int = DEFAULT_TRANSFER_PORT,
) -> None:
    """Announce service mDNS sampai stop_event diaktifkan."""
    try:
        from zeroconf import ServiceInfo, Zeroconf
    except ImportError as exc:
        raise DiscoveryUnavailable("Install python-zeroconf untuk discovery mDNS.") from exc
    _validate_port(transfer_port)
    service = ServiceInfo(
        ZEROCONF_SERVICE_TYPE,
        make_zeroconf_service_name(identity),
        addresses=_local_ipv4_addresses(),
        port=transfer_port,
        properties=make_zeroconf_properties(identity, transfer_port),
        server=f"lansend-{identity.device_id}.local.",
    )
    zeroconf = Zeroconf()
    registered = False
    try:
        zeroconf.register_service(service)
        registered = True
        stop_event.wait()
    finally:
        if registered:
            zeroconf.unregister_service(service)
        zeroconf.close()


def discover_zeroconf(
    identity: DeviceIdentity,
    *,
    timeout: float = DISCOVERY_TIMEOUT,
) -> list[DiscoveredDevice]:
    """Browse service mDNS lokal dan kembalikan device yang ditemukan."""
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= _MAX_SCAN_TIMEOUT:
        raise DiscoveryError(f"Timeout harus lebih dari 0 dan paling lama {_MAX_SCAN_TIMEOUT:g} detik.")
    try:
        from zeroconf import ServiceBrowser, Zeroconf
    except ImportError as exc:
        raise DiscoveryUnavailable("Install python-zeroconf untuk discovery mDNS.") from exc

    devices: dict[str, DiscoveredDevice] = {}
    zeroconf = Zeroconf()

    class Listener:
        def add_service(self, browser_zc: Any, service_type: str, name: str) -> None:
            self._read(browser_zc, service_type, name)

        def update_service(self, browser_zc: Any, service_type: str, name: str) -> None:
            self._read(browser_zc, service_type, name)

        def remove_service(self, browser_zc: Any, service_type: str, name: str) -> None:
            return None

        def _read(self, browser_zc: Any, service_type: str, name: str) -> None:
            info = browser_zc.get_service_info(service_type, name, timeout=1000)
            if info is None:
                return
            for address in info.parsed_addresses():
                try:
                    device = parse_zeroconf_properties(info.properties, address, info.port)
                except (DiscoveryError, UnicodeError):
                    continue
                if device.device_id != identity.device_id:
                    devices[device.device_id] = device
                    break

    listener = Listener()
    browser = ServiceBrowser(zeroconf, ZEROCONF_SERVICE_TYPE, handlers=[listener])
    try:
        time.sleep(timeout)
    finally:
        browser.cancel()
        zeroconf.close()
    return list(devices.values())
