"""Menu interaktif Rich untuk menjalankan LANSend dari terminal."""

from __future__ import annotations

import threading
from pathlib import Path

from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table

from lansend.config import AppConfig, ConfigError, load_config, save_config
from lansend.device_identity import DeviceIdentity, IdentityError, default_identity_path, load_or_create_identity
from lansend.discovery import (
    DiscoveredDevice,
    DiscoveryError,
    DiscoveryUnavailable,
    discover_devices,
    discover_zeroconf,
    serve_discovery,
    serve_zeroconf,
    zeroconf_available,
)
from lansend.transfer import (
    TransferError,
    TransferIntegrityError,
    TransferProgress,
    TransferRejected,
    receive_once,
    send_file,
)


def format_bytes(value: int) -> str:
    """Format ukuran byte agar ringkas di prompt dan tabel."""
    if value < 1024:
        return f"{value} B"
    units = ("KiB", "MiB", "GiB", "TiB")
    amount = float(value)
    for unit in units:
        amount /= 1024
        if amount < 1024 or unit == units[-1]:
            return f"{amount:.1f} {unit}"
    return f"{value} B"


def choose_file(console: Console) -> Path | None:
    """Buka file picker jika tersedia, lalu sediakan fallback untuk headless."""
    root = None
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        selected = filedialog.askopenfilename(title="Pilih file yang akan dikirim")
        if selected:
            return Path(selected).expanduser()
    except Exception:
        console.print("File picker tidak tersedia. Masukkan path file secara manual.", style="yellow")
    finally:
        if root is not None:
            root.destroy()

    entered = Prompt.ask("Path file (kosong untuk batal)", console=console).strip()
    return Path(entered).expanduser() if entered else None


class LanSendApp:
    """Orkestrator menu, identity, discovery responder, dan transfer."""

    def __init__(
        self,
        *,
        config: AppConfig | None = None,
        config_path: str | Path | None = None,
        identity: DeviceIdentity | None = None,
        console: Console | None = None,
    ) -> None:
        self.console = console or Console()
        self.config_path = Path(config_path) if config_path is not None else None
        self.config = (config or load_config(config_path)).validate()
        self.identity = identity or load_or_create_identity(
            default_identity_path(), device_name=self.config.device_name
        )
        self.devices: list[DiscoveredDevice] = []
        self._discovery_stop = threading.Event()
        self._discovery_thread: threading.Thread | None = None
        self._zeroconf_thread: threading.Thread | None = None
        self._discovery_error: Exception | None = None
        self._zeroconf_error: Exception | None = None

    def start(self) -> None:
        """Mulai responder discovery di background."""
        self._discovery_stop.clear()
        self._discovery_error = None
        self._zeroconf_error = None

        def worker() -> None:
            try:
                serve_discovery(
                    self.identity,
                    self._discovery_stop,
                    port=self.config.discovery_port,
                    transfer_port=self.config.transfer_port,
                )
            except Exception as exc:
                self._discovery_error = exc

        self._discovery_thread = threading.Thread(target=worker, name="lansend-discovery", daemon=True)
        self._discovery_thread.start()
        if zeroconf_available():
            def zeroconf_worker() -> None:
                try:
                    serve_zeroconf(
                        self.identity,
                        self._discovery_stop,
                        transfer_port=self.config.transfer_port,
                    )
                except Exception as exc:
                    self._zeroconf_error = exc

            self._zeroconf_thread = threading.Thread(
                target=zeroconf_worker, name="lansend-zeroconf", daemon=True
            )
            self._zeroconf_thread.start()

    def stop(self) -> None:
        """Hentikan responder discovery sebelum proses keluar."""
        self._discovery_stop.set()
        if self._discovery_thread is not None:
            self._discovery_thread.join(timeout=1)
            self._discovery_thread = None
        if self._zeroconf_thread is not None:
            self._zeroconf_thread.join(timeout=1)
            self._zeroconf_thread = None

    def _save_settings(self) -> None:
        save_config(self.config, self.config_path)

    def _restart_discovery(self) -> None:
        self.stop()
        self.start()

    def run(self) -> int:
        """Jalankan loop menu sampai pengguna memilih keluar."""
        self.start()
        try:
            while True:
                self._print_header()
                choice = Prompt.ask("Pilih menu [1-5]", choices=["1", "2", "3", "4", "5"], console=self.console)
                if choice == "1":
                    self.scan_devices()
                elif choice == "2":
                    self.send_menu()
                elif choice == "3":
                    self.receive_menu()
                elif choice == "4":
                    self.settings_menu()
                else:
                    self.console.print("Sampai jumpa.")
                    return 0
        except (KeyboardInterrupt, EOFError):
            self.console.print("\nLANSend dihentikan.")
            return 0
        finally:
            self.stop()

    def _print_header(self) -> None:
        self.console.print("\n[bold cyan]=== LANSend ===[/bold cyan]")
        self.console.print(f"Nama device ini: [bold]{self.identity.device_name}[/bold]")
        if self._discovery_error is not None:
            self.console.print(f"Responder discovery tidak aktif: {self._discovery_error}", style="yellow")
        if self._zeroconf_error is not None:
            self.console.print(f"Responder Zeroconf tidak aktif: {self._zeroconf_error}", style="yellow")

    def scan_devices(self) -> list[DiscoveredDevice]:
        self.console.print("Mencari device di jaringan lokal...")
        self.devices = []
        if zeroconf_available():
            try:
                self.devices = discover_zeroconf(self.identity, timeout=3)
            except (DiscoveryError, DiscoveryUnavailable, OSError) as exc:
                self.console.print(f"Zeroconf tidak tersedia, mencoba UDP: {exc}", style="yellow")
        if not self.devices:
            try:
                self.devices = discover_devices(
                    self.identity,
                    timeout=3,
                    port=self.config.discovery_port,
                )
            except (DiscoveryError, OSError) as exc:
                self.console.print(f"Discovery gagal: {exc}", style="red")
                self.devices = []
                return self.devices
        if not self.devices:
            self.console.print("Tidak ada device LANSend yang merespons.", style="yellow")
            return self.devices
        table = Table(title="Device di jaringan lokal")
        table.add_column("No.", justify="right")
        table.add_column("Nama")
        table.add_column("Alamat")
        table.add_column("Port")
        table.add_column("OS")
        for number, device in enumerate(self.devices, 1):
            table.add_row(str(number), device.device_name, device.address, str(device.port), device.platform)
        self.console.print(table)
        return self.devices

    def _choose_device(self) -> DiscoveredDevice | None:
        if not self.devices:
            self.scan_devices()
        if not self.devices:
            return None
        choice = Prompt.ask(
            "Pilih nomor device tujuan (kosong untuk batal)",
            choices=[str(number) for number in range(1, len(self.devices) + 1)] + [""],
            console=self.console,
        )
        return self.devices[int(choice) - 1] if choice else None

    def send_menu(self) -> None:
        device = self._choose_device()
        if device is None:
            return
        source = choose_file(self.console)
        if source is None:
            self.console.print("Pengiriman dibatalkan.")
            return
        if not source.is_file():
            self.console.print("File tidak ditemukan atau bukan file biasa.", style="red")
            return
        progress = TransferProgress(f"Mengirim {source.name}", console=self.console)
        try:
            with progress:
                result = send_file(
                    source,
                    device.address,
                    device.port,
                    identity=self.identity,
                    timeout=self.config.timeout,
                    max_file_size=self.config.max_file_size,
                    progress=progress,
                )
            self.console.print(f"File terkirim: {result.filename} ({format_bytes(result.size_bytes)})", style="green")
            if progress.stats is not None:
                self._print_stats(progress.stats.bytes_per_second, progress.stats.eta_seconds)
        except TransferRejected as exc:
            self.console.print(str(exc), style="yellow")
        except TransferError as exc:
            self.console.print(f"Pengiriman gagal: {exc}", style="red")

    def receive_menu(self) -> None:
        self.console.print(
            f"Mode terima aktif di port {self.config.transfer_port}. Tekan Ctrl+C untuk berhenti."
        )

        def confirm(offer: dict[str, object]) -> bool:
            sender = str(offer.get("sender_name") or offer.get("sender_id") or "Device tidak dikenal")
            filename = str(offer["filename"])
            size = format_bytes(int(offer["size_bytes"]))
            self.console.print(f"\nTawaran dari [bold]{sender}[/bold]: {filename} ({size})")
            return Confirm.ask("Terima file ini?", default=False, console=self.console)

        progress = TransferProgress("Menerima file", console=self.console)
        try:
            with progress:
                result = receive_once(
                    "0.0.0.0",
                    self.config.transfer_port,
                    self.config.save_dir,
                    confirm=confirm,
                    timeout=self.config.timeout,
                    max_file_size=self.config.max_file_size,
                    progress=progress,
                )
            if not result.accepted:
                self.console.print("Tawaran ditolak.", style="yellow")
            else:
                self.console.print(f"File tersimpan di {result.path}", style="green")
                if progress.stats is not None:
                    self._print_stats(progress.stats.bytes_per_second, progress.stats.eta_seconds)
        except (TransferIntegrityError, TransferError) as exc:
            self.console.print(f"Penerimaan gagal: {exc}", style="red")
        except KeyboardInterrupt:
            self.console.print("\nMode terima dihentikan.")

    def _print_stats(self, bytes_per_second: float, eta_seconds: float | None) -> None:
        speed = format_bytes(int(bytes_per_second)) + "/s"
        eta = "selesai" if eta_seconds in (None, 0.0) else f"{eta_seconds:.1f} detik"
        self.console.print(f"Kecepatan: {speed}; ETA: {eta}")

    def settings_menu(self) -> None:
        while True:
            self.console.print("\n[bold]Pengaturan[/bold]")
            self.console.print(f"1. Nama device: {self.identity.device_name}")
            self.console.print(f"2. Folder simpan: {self.config.save_dir}")
            self.console.print(f"3. Port transfer: {self.config.transfer_port}")
            self.console.print(f"4. Port discovery: {self.config.discovery_port}")
            self.console.print(f"5. Batas ukuran file: {format_bytes(self.config.max_file_size)}")
            self.console.print("6. Kembali")
            choice = Prompt.ask("Pilih pengaturan [1-6]", choices=[str(number) for number in range(1, 7)], console=self.console)
            try:
                if choice == "1":
                    self._change_device_name()
                elif choice == "2":
                    self._change_save_dir()
                elif choice == "3":
                    self._change_port("transfer_port", "Port transfer baru")
                elif choice == "4":
                    self._change_port("discovery_port", "Port discovery baru", restart_discovery=True)
                elif choice == "5":
                    self._change_max_file_size()
                else:
                    return
            except (ConfigError, IdentityError, OSError) as exc:
                self.console.print(f"Pengaturan tidak disimpan: {exc}", style="red")

    def _change_device_name(self) -> None:
        name = Prompt.ask("Nama device baru", default=self.identity.device_name, console=self.console).strip()
        self.identity = load_or_create_identity(default_identity_path(), device_name=name)
        self.config.device_name = name
        self._save_settings()

    def _change_save_dir(self) -> None:
        value = Prompt.ask("Folder simpan baru", default=str(self.config.save_dir), console=self.console)
        folder = Path(value).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        self.config.save_dir = folder
        self._save_settings()

    def _change_port(self, field: str, prompt: str, restart_discovery: bool = False) -> None:
        value = Prompt.ask(prompt, default=str(getattr(self.config, field)), console=self.console)
        try:
            port = int(value)
        except ValueError as exc:
            raise ConfigError("Port harus berupa bilangan bulat.") from exc
        old_port = getattr(self.config, field)
        setattr(self.config, field, port)
        try:
            self.config.validate()
        except ConfigError:
            setattr(self.config, field, old_port)
            raise
        self._save_settings()
        if restart_discovery:
            self._restart_discovery()

    def _change_max_file_size(self) -> None:
        current_mb = max(1, self.config.max_file_size // (1024 * 1024))
        value = Prompt.ask("Batas file dalam MiB", default=str(current_mb), console=self.console)
        try:
            megabytes = int(value)
        except ValueError as exc:
            raise ConfigError("Batas file harus berupa bilangan bulat MiB.") from exc
        if megabytes < 0:
            raise ConfigError("Batas file tidak boleh negatif.")
        self.config.max_file_size = megabytes * 1024 * 1024
        self._save_settings()


def run(config_path: str | Path | None = None) -> int:
    """Entry point yang dipakai oleh main.py."""
    try:
        app = LanSendApp(config_path=config_path)
    except (ConfigError, IdentityError, OSError) as exc:
        Console().print(f"LANSend tidak dapat dimulai: {exc}", style="red")
        return 1
    return app.run()
