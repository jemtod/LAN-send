"""Penerima file melalui koneksi TCP LANSend."""

from __future__ import annotations

import hashlib
import hmac
import os
import socket
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from lansend.protocol import ProtocolError, safe_filename

from .common import (
    CHUNK_SIZE,
    DEFAULT_MAX_FILE_SIZE,
    DEFAULT_TIMEOUT,
    TransferError,
    receive_message,
    send_message,
    validate_transfer_options,
)

ConfirmCallback = Callable[[dict[str, object]], bool]
ProgressCallback = Callable[[int, int], None]


class TransferIntegrityError(TransferError):
    """Checksum data yang diterima tidak cocok dengan offer."""


@dataclass(frozen=True)
class ReceivedFile:
    accepted: bool
    filename: str
    size_bytes: int
    sha256: str | None
    path: Path | None


def _destination_path(folder: Path, filename: str) -> Path:
    """Pilih path baru agar file yang sudah ada tidak ditimpa."""
    candidate = folder / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    for number in range(1, 10_000):
        candidate = folder / f"{stem} ({number}){suffix}"
        if not candidate.exists():
            return candidate
    raise TransferError("Tidak dapat menemukan nama file tujuan yang kosong.")


def _reject(connection: socket.socket, reason: str) -> ReceivedFile:
    send_message(connection, {"type": "reject", "reason": reason})
    return ReceivedFile(False, "", 0, None, None)


def receive_file(
    connection: socket.socket,
    destination_dir: str | Path,
    *,
    confirm: ConfirmCallback,
    timeout: float = DEFAULT_TIMEOUT,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    chunk_size: int = CHUNK_SIZE,
    progress: ProgressCallback | None = None,
) -> ReceivedFile:
    """Terima satu offer dan minta konfirmasi callback sebelum membaca file."""
    validate_transfer_options(timeout, max_file_size, chunk_size)
    if not callable(confirm):
        raise TypeError("confirm harus berupa callback.")
    connection.settimeout(timeout)
    try:
        offer = receive_message(connection)
    except TransferError:
        raise
    if offer["type"] != "offer":
        return _reject(connection, "Pesan pertama bukan offer file.")

    try:
        filename = safe_filename(str(offer["filename"]))
    except ProtocolError:
        return _reject(connection, "Nama file tidak valid.")
    size = offer["size_bytes"]
    digest = str(offer["sha256"]).lower()
    if size > max_file_size:
        return _reject(connection, "Ukuran file melebihi batas receiver.")

    try:
        accepted = bool(confirm(dict(offer)))
    except Exception as exc:
        raise TransferError("Callback konfirmasi receiver gagal.") from exc
    if not accepted:
        return _reject(connection, "Ditolak oleh pengguna.")

    folder = Path(destination_dir)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        target = _destination_path(folder, filename)
    except OSError as exc:
        raise TransferError("Folder tujuan tidak dapat disiapkan.") from exc
    temporary = folder / f".{target.name}.{uuid.uuid4().hex}.part"
    received = 0
    digest_builder = hashlib.sha256()
    send_message(connection, {"type": "accept"})
    try:
        with temporary.open("xb") as stream:
            while received < size:
                try:
                    chunk = connection.recv(min(chunk_size, size - received))
                except OSError as exc:
                    raise TransferError("Data file gagal diterima.") from exc
                if not chunk:
                    raise TransferError("Koneksi ditutup sebelum file selesai diterima.")
                stream.write(chunk)
                digest_builder.update(chunk)
                received += len(chunk)
                if progress is not None:
                    progress(received, size)
            stream.flush()
            os.fsync(stream.fileno())

        actual = digest_builder.hexdigest()
        if not hmac.compare_digest(actual, digest):
            raise TransferIntegrityError("Checksum file tidak cocok.")
        os.replace(temporary, target)
        return ReceivedFile(True, filename, received, actual, target)
    except (OSError, TransferError):
        temporary.unlink(missing_ok=True)
        raise


def receive_once(
    host: str,
    port: int,
    destination_dir: str | Path,
    *,
    confirm: ConfirmCallback,
    timeout: float = DEFAULT_TIMEOUT,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    chunk_size: int = CHUNK_SIZE,
    progress: ProgressCallback | None = None,
    on_ready: Callable[[int], None] | None = None,
) -> ReceivedFile:
    """Buka listener TCP, proses satu koneksi, lalu tutup listener."""
    validate_transfer_options(timeout, max_file_size, chunk_size)
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("port harus di antara 0 dan 65535.")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((host, port))
        listener.listen(1)
        listener.settimeout(timeout)
        bound_port = listener.getsockname()[1]
        if on_ready is not None:
            on_ready(bound_port)
        try:
            connection, _ = listener.accept()
        except OSError as exc:
            raise TransferError("Tidak ada koneksi masuk dalam batas waktu.") from exc
        with connection:
            return receive_file(
                connection,
                destination_dir,
                confirm=confirm,
                timeout=timeout,
                max_file_size=max_file_size,
                chunk_size=chunk_size,
                progress=progress,
            )
