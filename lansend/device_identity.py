"""Identitas lokal yang stabil untuk perangkat LANSend."""

from __future__ import annotations

import json
import os
import platform
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path


class IdentityError(ValueError):
    """Data identitas lokal tidak valid atau tidak dapat disimpan."""


@dataclass(frozen=True)
class DeviceIdentity:
    device_id: str
    device_name: str


def default_identity_path() -> Path:
    """Pilih lokasi konfigurasi pengguna tanpa dependensi tambahan."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "lansend" / "identity.json"


def _validate_name(name: str) -> str:
    if not isinstance(name, str):
        raise IdentityError("Nama perangkat harus berupa teks.")
    normalized = name.strip()
    if not normalized:
        raise IdentityError("Nama perangkat tidak boleh kosong.")
    if len(normalized) > 64 or any(ord(char) < 32 for char in normalized):
        raise IdentityError("Nama perangkat terlalu panjang atau mengandung karakter kontrol.")
    return normalized


def _save_identity(path: Path, identity: DeviceIdentity) -> None:
    temporary_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as stream:
            temporary_path = Path(stream.name)
            json.dump(
                {"device_id": identity.device_id, "device_name": identity.device_name},
                stream,
                ensure_ascii=False,
                indent=2,
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    except OSError as exc:
        raise IdentityError(f"Identitas tidak dapat disimpan ke {path}.") from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def load_or_create_identity(
    path: str | Path | None = None, *, device_name: str | None = None
) -> DeviceIdentity:
    """Muat identitas yang ada atau buat ID baru dan simpan secara atomik."""
    identity_path = Path(path) if path is not None else default_identity_path()
    if identity_path.exists():
        try:
            stored = json.loads(identity_path.read_text(encoding="utf-8"))
            device_id = stored["device_id"]
            stored_name = stored["device_name"]
            parsed_id = uuid.UUID(device_id)
            if str(parsed_id) != device_id or not isinstance(stored_name, str):
                raise ValueError("Format identitas tidak valid")
            name = _validate_name(device_name) if device_name is not None else _validate_name(stored_name)
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise IdentityError(f"Data identitas di {identity_path} tidak valid.") from exc
        identity = DeviceIdentity(device_id=device_id, device_name=name)
        if name != stored_name:
            _save_identity(identity_path, identity)
        return identity

    name = _validate_name(device_name if device_name is not None else platform.node() or "LANSend")
    identity = DeviceIdentity(device_id=str(uuid.uuid4()), device_name=name)
    _save_identity(identity_path, identity)
    return identity
