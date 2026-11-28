import hashlib

import pytest

from lansend.integrity import sha256_file, verify_sha256


def test_sha256_matches_standard_library(tmp_path):
    sample = tmp_path / "contoh.bin"
    sample.write_bytes(b"isi file untuk checksum" * 100)

    expected = hashlib.sha256(sample.read_bytes()).hexdigest()
    assert sha256_file(sample, chunk_size=17) == expected
    assert verify_sha256(sample, expected)


def test_verify_sha256_detects_mismatch(tmp_path):
    sample = tmp_path / "contoh.txt"
    sample.write_text("data asli", encoding="utf-8")

    assert not verify_sha256(sample, "0" * 64)


def test_verify_sha256_rejects_malformed_digest(tmp_path):
    sample = tmp_path / "contoh.txt"
    sample.write_text("data", encoding="utf-8")

    with pytest.raises(ValueError):
        verify_sha256(sample, "bukan-hash")
