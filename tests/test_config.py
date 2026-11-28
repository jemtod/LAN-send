import json

import pytest

from lansend.config import AppConfig, ConfigError, load_config, save_config


def test_config_round_trip(tmp_path):
    path = tmp_path / "config.json"
    original = AppConfig(
        device_name="Laptop Jama",
        save_dir=tmp_path / "files",
        discovery_port=46000,
        transfer_port=46001,
        max_file_size=1234,
        timeout=12,
    )

    save_config(original, path)
    loaded = load_config(path)

    assert loaded.device_name == "Laptop Jama"
    assert loaded.save_dir == tmp_path / "files"
    assert loaded.discovery_port == 46000
    assert loaded.transfer_port == 46001
    assert loaded.max_file_size == 1234
    assert loaded.timeout == 12.0


def test_config_defaults_when_file_is_missing(tmp_path):
    loaded = load_config(tmp_path / "missing.json")

    assert loaded.device_name is None
    assert loaded.discovery_port != loaded.transfer_port


@pytest.mark.parametrize(
    "updates",
    [
        {"discovery_port": 40000, "transfer_port": 40000},
        {"discovery_port": 0},
        {"max_file_size": -1},
        {"device_name": ""},
    ],
)
def test_config_rejects_unsafe_values(updates):
    config = AppConfig(**updates)

    with pytest.raises(ConfigError):
        config.validate()


def test_config_rejects_malformed_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(["wrong"]), encoding="utf-8")

    with pytest.raises(ConfigError):
        load_config(path)
