import json
import uuid

from lansend.device_identity import load_or_create_identity


def test_identity_is_created_and_loaded_from_disk(tmp_path):
    config = tmp_path / "nested" / "identity.json"

    first = load_or_create_identity(config, device_name="  Laptop Jama  ")
    second = load_or_create_identity(config)

    assert uuid.UUID(first.device_id)
    assert first.device_name == "Laptop Jama"
    assert second == first
    assert json.loads(config.read_text(encoding="utf-8"))["device_id"] == first.device_id


def test_identity_name_can_be_changed_without_changing_id(tmp_path):
    config = tmp_path / "identity.json"
    first = load_or_create_identity(config, device_name="Laptop")

    renamed = load_or_create_identity(config, device_name="Laptop rumah")

    assert renamed.device_id == first.device_id
    assert renamed.device_name == "Laptop rumah"


def test_new_identity_paths_get_different_ids(tmp_path):
    first = load_or_create_identity(tmp_path / "one.json")
    second = load_or_create_identity(tmp_path / "two.json")

    assert first.device_id != second.device_id
