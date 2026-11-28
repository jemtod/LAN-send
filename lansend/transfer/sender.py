"""Pengirim file melalui koneksi TCP LANSend."""

from __future__ import annotations

import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from lansend.device_identity import DeviceIdentity
from lansend.integrity import sha256_file

from .common import (
    CHUNK_SIZE,
    DEFAULT_MAX_FILE_SIZE,
    DEFAULT_TIMEOUT,
    TransferError,
    receive_message,
    send_message,
    validate_transfer_options,
)

ProgressCallback = Callable[[int, int], None]


class TransferRejected(TransferError):
    """Receiver menolak offer file."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(f"Transfer ditolak: {reason}")


@dataclass(frozen=True)
class TransferResult:
    filename: str
    size_bytes: int
    sha256: str


def _validate_file(path: Path, max_file_size: int) -> int:
    try:
        if not path.is_file():
            raise TransferError("Path sumber bukan file biasa.")
        size = path.stat().st_size
    except OSError as exc:
        raise TransferError("File sumber tidak dapat dibaca.") from exc
    if size > max_file_size:
        raise TransferError("Ukuran file melebihi batas transfer.")
    return size


def send_file(
    path: str | Path,
    host: str,
    port: int,
    *,
    identity: DeviceIdentity | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    chunk_size: int = CHUNK_SIZE,
    progress: ProgressCallback | None = None,
) -> TransferResult:
    """Tawarkan file, tunggu konfirmasi receiver, lalu kirim data streaming."""
    validate_transfer_options(timeout, max_file_size, chunk_size)
    source = Path(path)
    size = _validate_file(source, max_file_size)
    try:
        filename = source.name
        digest = sha256_file(source, chunk_size=chunk_size)
    except (OSError, ValueError) as exc:
        raise TransferError("Checksum file sumber tidak dapat dihitung.") from exc

    offer: dict[str, object] = {
        "type": "offer",
        "filename": filename,
        "size_bytes": size,
        "sha256": digest,
    }
    if identity is not None:
        offer["sender_id"] = identity.device_id
        offer["sender_name"] = identity.device_name

    try:
        connection = socket.create_connection((host, port), timeout=timeout)
    except OSError as exc:
        raise TransferError("Tidak dapat terhubung ke receiver.") from exc

    with connection:
        connection.settimeout(timeout)
        send_message(connection, offer)
        reply = receive_message(connection)
        if reply["type"] == "reject":
            raise TransferRejected(str(reply["reason"]))
        if reply["type"] != "accept":
            raise TransferError("Receiver mengirim balasan handshake yang tidak dikenal.")

        sent = 0
        try:
            with source.open("rb") as stream:
                while True:
                    chunk = stream.read(chunk_size)
                    if not chunk:
                        break
                    connection.sendall(chunk)
                    sent += len(chunk)
                    if progress is not None:
                        progress(sent, size)
        except (OSError, ConnectionError) as exc:
            raise TransferError("Data file gagal dikirim.") from exc
        if sent != size:
            raise TransferError("Ukuran file berubah saat transfer.")
    return TransferResult(filename=filename, size_bytes=size, sha256=digest)
