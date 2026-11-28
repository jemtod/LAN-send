"""Pengaturan LANSend yang disimpan sebagai JSON di folder konfigurasi pengguna."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from lansend.transfer.common import DEFAULT_MAX_FILE_SIZE, DEFAULT_TIMEOUT

DEFAULT_DISCOVERY_PORT = 45870
DEFAULT_TRANSFER_PORT = 45871


class ConfigError(ValueError):
    """Isi konfigurasi tidak valid atau tidak dapat disimpan."""


def default_config_path() -> Path:
    """Lokasi config sesuai konvensi Linux, macOS, dan Windows."""
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "lansend" / "config.json"


def default_save_dir() -> Path:
    """Folder tujuan default yang mudah ditemukan pengguna."""
    return Path.home() / "Downloads" / "LANSend"


def _validate_port(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ConfigError(f"{field} harus berupa port antara 1 dan 65535.")
    return value


def _validate_name(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("Nama device harus berupa teks yang tidak kosong.")
    normalized = value.strip()
    if len(normalized) > 64 or any(ord(char) < 32 for char in normalized):
        raise ConfigError("Nama device terlalu panjang atau mengandung karakter kontrol.")
    return normalized


@dataclass
class AppConfig:
    """Semua pengaturan yang dibutuhkan menu dan transfer."""

    device_name: str | None = None
    save_dir: Path = default_save_dir()
    discovery_port: int = DEFAULT_DISCOVERY_PORT
    transfer_port: int = DEFAULT_TRANSFER_PORT
    max_file_size: int = DEFAULT_MAX_FILE_SIZE
    timeout: float = DEFAULT_TIMEOUT

    def validate(self) -> "AppConfig":
        self.device_name = _validate_name(self.device_name)
        self.save_dir = Path(self.save_dir).expanduser()
        if not str(self.save_dir):
            raise ConfigError("Folder simpan tidak boleh kosong.")
        self.discovery_port = _validate_port(self.discovery_port, "Port discovery")
        self.transfer_port = _validate_port(self.transfer_port, "Port transfer")
        if self.discovery_port == self.transfer_port:
            raise ConfigError("Port discovery dan transfer harus berbeda.")
        if isinstance(self.max_file_size, bool) or not isinstance(self.max_file_size, int) or self.max_file_size < 0:
            raise ConfigError("Batas ukuran file harus berupa bilangan bulat nol atau lebih.")
        if isinstance(self.timeout, bool) or not isinstance(self.timeout, (int, float)) or not 0 < self.timeout <= 300:
            raise ConfigError("Timeout harus di antara 0 dan 300 detik.")
        self.timeout = float(self.timeout)
        return self

    def to_dict(self) -> dict[str, object]:
        self.validate()
        return {
            "device_name": self.device_name,
            "save_dir": str(self.save_dir),
            "discovery_port": self.discovery_port,
            "transfer_port": self.transfer_port,
            "max_file_size": self.max_file_size,
            "timeout": self.timeout,
        }


def load_config(path: str | Path | None = None) -> AppConfig:
    """Muat config, atau kembalikan default jika file belum ada."""
    config_path = Path(path) if path is not None else default_config_path()
    if not config_path.exists():
        return AppConfig().validate()
    try:
        stored = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Config di {config_path} tidak dapat dibaca.") from exc
    if not isinstance(stored, dict):
        raise ConfigError("Isi config harus berupa objek JSON.")
    try:
        config = AppConfig(
            device_name=stored.get("device_name"),
            save_dir=Path(stored.get("save_dir", str(default_save_dir()))),
            discovery_port=stored.get("discovery_port", DEFAULT_DISCOVERY_PORT),
            transfer_port=stored.get("transfer_port", DEFAULT_TRANSFER_PORT),
            max_file_size=stored.get("max_file_size", DEFAULT_MAX_FILE_SIZE),
            timeout=stored.get("timeout", DEFAULT_TIMEOUT),
        )
        return config.validate()
    except (TypeError, ValueError) as exc:
        if isinstance(exc, ConfigError):
            raise
        raise ConfigError(f"Isi config di {config_path} tidak valid.") from exc


def save_config(config: AppConfig, path: str | Path | None = None) -> Path:
    """Simpan config secara atomik agar file tidak rusak saat proses berhenti."""
    config_path = Path(path) if path is not None else default_config_path()
    temporary_path: Path | None = None
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=config_path.parent, prefix=f".{config_path.name}.", delete=False
        ) as stream:
            temporary_path = Path(stream.name)
            json.dump(config.to_dict(), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, config_path)
    except OSError as exc:
        raise ConfigError(f"Config tidak dapat disimpan ke {config_path}.") from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return config_path
