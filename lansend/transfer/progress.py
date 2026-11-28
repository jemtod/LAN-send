"""Pelacak progress transfer dengan kecepatan dan estimasi waktu."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Any


@dataclass(frozen=True)
class TransferStats:
    """Snapshot progress yang dapat dipakai UI Rich atau UI lain."""

    transferred: int
    total: int
    elapsed_seconds: float
    bytes_per_second: float
    eta_seconds: float | None


class TransferProgress:
    """Callback progress yang menyimpan statistik dan opsional menampilkan Rich."""

    def __init__(
        self,
        description: str,
        *,
        console: Any | None = None,
        use_rich: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not isinstance(description, str) or not description.strip():
            raise ValueError("description tidak boleh kosong.")
        self.description = description
        self.console = console
        self.use_rich = use_rich
        self._clock = clock
        self._started_at: float | None = None
        self._stats: TransferStats | None = None
        self._progress: Any | None = None
        self._task_id: int | None = None
        self._closed = False

    @property
    def stats(self) -> TransferStats | None:
        """Statistik terakhir, atau None sebelum callback pertama dipanggil."""
        return self._stats

    def start(self) -> "TransferProgress":
        """Mulai timer dan progress Rich bila library tersedia."""
        if self._closed:
            raise RuntimeError("Progress sudah ditutup.")
        if self._started_at is not None:
            return self
        self._started_at = self._clock()
        if self.use_rich:
            try:
                from rich.progress import (
                    BarColumn,
                    Progress,
                    TaskProgressColumn,
                    TextColumn,
                    TimeRemainingColumn,
                    TransferSpeedColumn,
                )

                self._progress = Progress(
                    TextColumn("{task.description}"),
                    BarColumn(),
                    TaskProgressColumn(),
                    TransferSpeedColumn(),
                    TimeRemainingColumn(),
                    console=self.console,
                )
                self._progress.start()
            except ImportError:
                # Core transfer tetap dapat digunakan tanpa dependensi UI.
                self._progress = None
        return self

    def update(self, transferred: int, total: int) -> TransferStats:
        """Perbarui jumlah byte dan kembalikan snapshot statistik terbaru."""
        if isinstance(transferred, bool) or not isinstance(transferred, int):
            raise ValueError("transferred harus berupa bilangan bulat.")
        if isinstance(total, bool) or not isinstance(total, int):
            raise ValueError("total harus berupa bilangan bulat.")
        if total < 0 or transferred < 0 or transferred > total:
            raise ValueError("Nilai progress harus memenuhi 0 <= transferred <= total.")
        if self._closed:
            raise RuntimeError("Progress sudah ditutup.")
        self.start()
        elapsed = max(0.0, self._clock() - self._started_at)  # type: ignore[operator]
        speed = transferred / elapsed if elapsed > 0 else 0.0
        remaining = total - transferred
        eta = (remaining / speed) if speed > 0 and remaining else (0.0 if remaining == 0 else None)
        self._stats = TransferStats(transferred, total, elapsed, speed, eta)
        if self._progress is not None:
            if self._task_id is None:
                self._task_id = self._progress.add_task(self.description, total=total)
            self._progress.update(self._task_id, completed=transferred, total=total)
        return self._stats

    def __call__(self, transferred: int, total: int) -> TransferStats:
        return self.update(transferred, total)

    def close(self) -> None:
        """Hentikan tampilan Rich tanpa menghapus statistik terakhir."""
        if self._closed:
            return
        if self._progress is not None:
            self._progress.stop()
            self._progress = None
        self._closed = True

    def __enter__(self) -> "TransferProgress":
        return self.start()

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self.close()
