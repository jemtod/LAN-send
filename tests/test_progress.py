import pytest

from lansend.transfer.progress import TransferProgress


def test_progress_calculates_speed_and_eta_without_rich():
    now = iter([10.0, 12.0, 14.0])
    progress = TransferProgress("Mengirim", use_rich=False, clock=lambda: next(now))

    first = progress.update(50, 100)
    second = progress.update(100, 100)
    progress.close()

    assert first.elapsed_seconds == 2.0
    assert first.bytes_per_second == 25.0
    assert first.eta_seconds == 2.0
    assert second.transferred == 100
    assert second.eta_seconds == 0.0


def test_progress_rejects_invalid_ranges():
    progress = TransferProgress("Mengirim", use_rich=False)

    with pytest.raises(ValueError):
        progress.update(2, 1)
    with pytest.raises(ValueError):
        progress.update(-1, 10)
    with pytest.raises(ValueError):
        progress.update(1, True)


def test_progress_cannot_update_after_close():
    progress = TransferProgress("Mengirim", use_rich=False)
    progress.close()

    with pytest.raises(RuntimeError):
        progress.update(0, 0)
