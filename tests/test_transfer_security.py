import pytest

from lansend.transfer.common import TransferError, validate_transfer_options
from lansend.transfer.sender import send_file


def test_sender_enforces_maximum_size_before_connecting(tmp_path):
    source = tmp_path / "besar.bin"
    source.write_bytes(b"1234")

    with pytest.raises(TransferError, match="batas transfer"):
        send_file(source, "127.0.0.1", 1, max_file_size=3)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"timeout": 0},
        {"timeout": 301},
        {"max_file_size": -1},
        {"chunk_size": 0},
        {"chunk_size": 4 * 1024 * 1024 + 1},
    ],
)
def test_transfer_options_have_safe_bounds(kwargs):
    with pytest.raises(ValueError):
        validate_transfer_options(
            kwargs.get("timeout", 30),
            kwargs.get("max_file_size", 100),
            kwargs.get("chunk_size", 64 * 1024),
        )
