"""Utilitas checksum SHA-256 untuk file yang dikirim atau diterima."""

from __future__ import annotations

import hashlib
import hmac
import re
from pathlib import Path

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def sha256_file(path: str | Path, *, chunk_size: int = 1024 * 1024) -> str:
    """Hitung SHA-256 secara streaming agar penggunaan memori tetap kecil."""
    if chunk_size <= 0:
        raise ValueError("chunk_size harus lebih besar dari nol.")
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: str | Path, expected: str) -> bool:
    """Bandingkan checksum file dengan nilai yang diharapkan."""
    if not isinstance(expected, str) or not _SHA256_RE.fullmatch(expected):
        raise ValueError("Checksum SHA-256 harus berisi 64 digit heksadesimal.")
    actual = sha256_file(path)
    return hmac.compare_digest(actual, expected.lower())
