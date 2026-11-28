"""Bantuan framing pesan untuk koneksi TCP LANSend."""

from __future__ import annotations

import socket

from lansend.protocol import MAX_MESSAGE_BYTES, ProtocolError, deserialize_message, serialize_message

CHUNK_SIZE = 64 * 1024
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_FILE_SIZE = 10 * 1024 * 1024 * 1024


class TransferError(ConnectionError):
    """Transfer tidak dapat diselesaikan."""


def send_message(connection: socket.socket, message: dict[str, object]) -> None:
    """Kirim satu pesan JSON berakhiran newline."""
    try:
        connection.sendall(serialize_message(message))
    except (OSError, ProtocolError) as exc:
        raise TransferError("Pesan transfer tidak dapat dikirim.") from exc


def receive_message(connection: socket.socket) -> dict[str, object]:
    """Baca satu pesan JSON dari TCP tanpa menunggu data file."""
    buffer = bytearray()
    while len(buffer) <= MAX_MESSAGE_BYTES:
        try:
            chunk = connection.recv(min(CHUNK_SIZE, MAX_MESSAGE_BYTES + 1 - len(buffer)))
        except OSError as exc:
            raise TransferError("Pesan transfer tidak dapat dibaca.") from exc
        if not chunk:
            raise TransferError("Koneksi ditutup sebelum handshake selesai.")
        buffer.extend(chunk)
        newline = buffer.find(b"\n")
        if newline >= 0:
            if newline > MAX_MESSAGE_BYTES:
                raise TransferError("Handshake melebihi batas ukuran.")
            try:
                return deserialize_message(bytes(buffer[:newline]))
            except ProtocolError as exc:
                raise TransferError("Handshake transfer tidak valid.") from exc
    raise TransferError("Handshake melebihi batas ukuran.")


def validate_transfer_options(timeout: float, max_file_size: int, chunk_size: int) -> None:
    """Validasi parameter transfer agar tidak menghasilkan loop atau batas negatif."""
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 300:
        raise ValueError("timeout harus di antara 0 dan 300 detik.")
    if isinstance(max_file_size, bool) or not isinstance(max_file_size, int) or max_file_size < 0:
        raise ValueError("max_file_size harus berupa bilangan bulat nol atau lebih.")
    if isinstance(chunk_size, bool) or not isinstance(chunk_size, int) or not 1 <= chunk_size <= 4 * 1024 * 1024:
        raise ValueError("chunk_size harus di antara 1 byte dan 4 MiB.")
