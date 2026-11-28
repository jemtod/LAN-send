import socket
import threading

import pytest

from lansend.device_identity import DeviceIdentity
from lansend.integrity import sha256_file
from lansend.transfer.receiver import TransferIntegrityError, receive_file, receive_once
from lansend.transfer.sender import TransferRejected, send_file


def _sockets_available():
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return False
    probe.close()
    return True


pytestmark = pytest.mark.skipif(
    not _sockets_available(), reason="Runtime test environment tidak mengizinkan socket TCP."
)


def test_localhost_transfer_requires_confirmation_and_verifies_checksum(tmp_path):
    source = tmp_path / "laporan.txt"
    source.write_bytes(b"data lokal\n" * 200)
    destination = tmp_path / "received"
    ready = threading.Event()
    port_holder: list[int] = []
    receiver_result = []
    receiver_errors = []

    def on_ready(port):
        port_holder.append(port)
        ready.set()

    def run_receiver():
        try:
            receiver_result.append(
                receive_once(
                    "127.0.0.1",
                    0,
                    destination,
                    confirm=lambda offer: offer["sender_name"] == "Laptop pengirim",
                    on_ready=on_ready,
                    chunk_size=19,
                )
            )
        except Exception as exc:  # diteruskan ke thread utama agar assertion jelas
            receiver_errors.append(exc)

    thread = threading.Thread(target=run_receiver)
    thread.start()
    assert ready.wait(2)

    sent = send_file(
        source,
        "127.0.0.1",
        port_holder[0],
        identity=DeviceIdentity("sender-id", "Laptop pengirim"),
        chunk_size=19,
    )
    thread.join(2)

    assert not receiver_errors
    assert sent.size_bytes == source.stat().st_size
    received = receiver_result[0]
    assert received.accepted is True
    assert received.path == destination / "laporan.txt"
    assert received.path.read_bytes() == source.read_bytes()
    assert received.sha256 == sha256_file(source)


def test_receiver_rejects_without_reading_file(tmp_path):
    source = tmp_path / "laporan.txt"
    source.write_text("rahasia", encoding="utf-8")
    destination = tmp_path / "received"
    ready = threading.Event()
    port_holder: list[int] = []

    def run_receiver():
        receive_once(
            "127.0.0.1",
            0,
            destination,
            confirm=lambda offer: False,
            on_ready=lambda port: (port_holder.append(port), ready.set()),
        )

    thread = threading.Thread(target=run_receiver)
    thread.start()
    assert ready.wait(2)

    with pytest.raises(TransferRejected, match="pengguna"):
        send_file(source, "127.0.0.1", port_holder[0])
    thread.join(2)
    assert not list(destination.glob("**/*")) if destination.exists() else True


def test_receiver_removes_corrupt_temporary_file(tmp_path):
    server, client = socket.socketpair()
    errors = []

    def run_receiver():
        try:
            receive_file(
                server,
                tmp_path,
                confirm=lambda offer: True,
                chunk_size=3,
            )
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=run_receiver)
    thread.start()
    from lansend.transfer.common import send_message

    send_message(
        client,
        {"type": "offer", "filename": "data.txt", "size_bytes": 4, "sha256": "0" * 64},
    )
    assert client.recv(1024) == b'{"type":"accept"}\n'
    client.sendall(b"data")
    client.close()
    thread.join(2)
    server.close()

    assert errors and isinstance(errors[0], TransferIntegrityError)
    assert not list(tmp_path.glob(".*.part"))
