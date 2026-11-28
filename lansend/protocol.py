"""Serialisasi dan validasi pesan JSON LANSend."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

MAX_MESSAGE_BYTES = 64 * 1024
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class ProtocolError(ValueError):
    """Pesan tidak sesuai dengan format protokol LANSend."""


def safe_filename(filename: str) -> str:
    """Ambil nama file dari jalur lintas platform tanpa membawa jalurnya."""
    if not isinstance(filename, str):
        raise ProtocolError("Nama file harus berupa teks.")
    if "\x00" in filename:
        raise ProtocolError("Nama file mengandung karakter yang tidak valid.")

    # Pengirim Linux dan Windows dapat mengirim pemisah jalur yang berbeda.
    basename = filename.replace("\\", "/").rsplit("/", maxsplit=1)[-1]
    if basename in {"", ".", ".."}:
        raise ProtocolError("Nama file kosong atau tidak valid.")
    if len(basename.encode("utf-8")) > 255:
        raise ProtocolError("Nama file melebihi batas 255 byte.")
    if any(ord(char) < 32 for char in basename):
        raise ProtocolError("Nama file mengandung karakter kontrol.")
    if any(char in basename for char in '<>:"|?*'):
        raise ProtocolError("Nama file mengandung karakter yang tidak didukung.")
    if basename.endswith((".", " ")):
        raise ProtocolError("Nama file tidak boleh diakhiri titik atau spasi.")

    # Windows menganggap nama perangkat ini khusus, termasuk bila ada ekstensi.
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"COM{number}" for number in range(1, 10))
    reserved.update(f"LPT{number}" for number in range(1, 10))
    if basename.split(".", maxsplit=1)[0].upper() in reserved:
        raise ProtocolError("Nama file termasuk nama perangkat khusus Windows.")
    return basename


def validate_message(message: Mapping[str, Any]) -> dict[str, Any]:
    """Validasi satu pesan dan kembalikan salinan dictionary-nya."""
    if not isinstance(message, Mapping):
        raise ProtocolError("Pesan harus berupa objek JSON.")
    data = dict(message)
    if not all(isinstance(key, str) for key in data):
        raise ProtocolError("Nama field pesan harus berupa teks.")

    message_type = data.get("type")
    schemas: dict[str, tuple[set[str], set[str]]] = {
        "discover": (
            {"type", "device_id", "device_name", "lansend_version"},
            set(),
        ),
        "device": (
            {"type", "device_id", "device_name", "platform", "lansend_version"},
            {"transfer_port"},
        ),
        "offer": (
            {"type", "filename", "size_bytes", "sha256"},
            {"sender_id", "sender_name"},
        ),
        "accept": ({"type"}, set()),
        "reject": ({"type", "reason"}, set()),
    }
    if not isinstance(message_type, str) or message_type not in schemas:
        raise ProtocolError("Jenis pesan tidak dikenal.")

    required, optional = schemas[message_type]
    missing = required - data.keys()
    extra = data.keys() - required - optional
    if missing:
        raise ProtocolError(f"Field wajib tidak ditemukan: {', '.join(sorted(missing))}.")
    if extra:
        raise ProtocolError(f"Field tidak dikenal: {', '.join(sorted(extra))}.")

    for field in ("device_id", "device_name", "lansend_version", "platform", "sender_id", "sender_name", "reason"):
        if field in data:
            value = data[field]
            if not isinstance(value, str) or not value.strip():
                raise ProtocolError(f"Field {field} harus berupa teks yang tidak kosong.")
            if len(value) > 255:
                raise ProtocolError(f"Field {field} terlalu panjang.")

    if message_type == "offer":
        filename = data["filename"]
        safe_filename(filename)
        size = data["size_bytes"]
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ProtocolError("size_bytes harus berupa bilangan bulat nol atau lebih.")
        if not isinstance(data["sha256"], str) or not _SHA256_RE.fullmatch(data["sha256"]):
            raise ProtocolError("sha256 harus berisi 64 digit heksadesimal.")

    if "transfer_port" in data:
        transfer_port = data["transfer_port"]
        if isinstance(transfer_port, bool) or not isinstance(transfer_port, int) or not 1 <= transfer_port <= 65535:
            raise ProtocolError("transfer_port harus berada di antara 1 dan 65535.")

    return data


def serialize_message(message: Mapping[str, Any]) -> bytes:
    """Validasi pesan dan ubah menjadi JSON UTF-8 berakhiran newline."""
    validated = validate_message(message)
    try:
        payload = (json.dumps(validated, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ProtocolError("Pesan tidak dapat diubah menjadi JSON.") from exc
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ProtocolError("Pesan melebihi batas ukuran.")
    return payload


def deserialize_message(payload: bytes | str) -> dict[str, Any]:
    """Baca satu objek JSON dari bytes UTF-8 atau teks."""
    if isinstance(payload, bytes):
        if len(payload) > MAX_MESSAGE_BYTES:
            raise ProtocolError("Pesan melebihi batas ukuran.")
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError("Pesan bukan UTF-8 yang valid.") from exc
    elif isinstance(payload, str):
        try:
            encoded_size = len(payload.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise ProtocolError("Pesan berisi teks Unicode yang tidak valid.") from exc
        if encoded_size > MAX_MESSAGE_BYTES:
            raise ProtocolError("Pesan melebihi batas ukuran.")
        text = payload
    else:
        raise ProtocolError("Pesan harus berupa bytes atau teks.")

    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ProtocolError("Format JSON tidak valid.") from exc
    return validate_message(parsed)
