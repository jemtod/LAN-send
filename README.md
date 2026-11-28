# LANSend

Local, peer-to-peer file transfer for Linux and Windows devices on the same WiFi or LAN.

LANSend runs from a terminal and sends files directly between devices. It does not upload files to a cloud service, require an account, or depend on an internet connection during a transfer.

## What LANSend does

| Capability | Details |
| --- | --- |
| Device discovery | Zeroconf/mDNS when available, with UDP broadcast fallback |
| File transfer | Direct TCP connection between the two devices |
| Receiver approval | The receiver must approve every incoming file manually |
| Integrity check | SHA-256 is calculated before and after transfer |
| User interface | Numbered terminal menu with Rich progress output |
| Supported platforms | Linux and Windows with Python 3.11 or newer |

## How a transfer works

```mermaid
sequenceDiagram
    participant A as Sender
    participant N as Local network
    participant B as Receiver
    A->>N: Discover LANSend devices
    N-->>A: Device name, address, and transfer port
    A->>B: Offer filename, size, and SHA-256
    B-->>A: Accept or reject after user confirmation
    A->>B: Stream file chunks over TCP
    B->>B: Verify SHA-256 and move the file into place
```

## Requirements

- Python 3.11 or newer
- Linux or Windows
- Both devices connected to the same reachable WiFi or LAN
- A firewall rule that permits the LANSend ports on the local network profile

## Clone and install

Clone the repository on each device. Replace `YOUR_REPOSITORY_URL` with the URL of your Git repository:

```bash
git clone YOUR_REPOSITORY_URL LANSend
cd LANSend
```

Create a virtual environment:

```bash
# Linux or macOS
python3 -m venv .venv
source .venv/bin/activate

# Windows PowerShell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
```

Install the project dependencies:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`rich` provides the menu and progress display. `zeroconf` provides mDNS discovery. The application keeps the UDP discovery path as a fallback when Zeroconf is unavailable or blocked by the network.

## Start the application

Run this command from the project directory on both devices:

```bash
python main.py
```

The project name and application name are `lansend`. `python main.py` is the supported entry point and does not require packaging the project as a system-wide command.

## Send a file between two devices

Use one device as the receiver and the other as the sender.

### Device A: wait for a file

1. Start LANSend with `python main.py`.
2. Choose `3. Mode terima`.
3. Leave the receiver waiting.
4. When an offer arrives, check the sender name, filename, and size.
5. Choose the confirmation prompt only if you want to accept the file.

### Device B: find Device A and send

1. Start LANSend with `python main.py`.
2. Choose `1. Cari device lain di jaringan`.
3. Choose `2. Kirim file ke device`.
4. Select Device A from the discovery list.
5. Pick a file in the file dialog, or enter its path manually when no display is available.
6. Wait for Device A to approve the offer.
7. Watch the transfer progress, speed, and estimated time remaining.

After the transfer, Device A verifies the SHA-256 digest before saving the completed file. The default destination folder is `Downloads/LANSend`. Use `4. Pengaturan` to change it.

## Main menu

```text
=== LANSend ===
Nama device ini: <device name>

1. Cari device lain di jaringan
2. Kirim file ke device
3. Mode terima (tunggu file masuk)
4. Pengaturan
5. Keluar
```

The settings menu can change the device name, destination folder, discovery port, transfer port, maximum file size, and timeout. Settings are stored in the user configuration directory.

## Discovery and transfer protocol

LANSend uses two local discovery methods:

1. Zeroconf announces `_lansend._tcp.local.` with the device metadata and TCP transfer port.
2. UDP broadcast sends a JSON `discover` message and collects JSON `device` responses when Zeroconf is unavailable.

The TCP handshake is one JSON object per line:

1. The sender sends an `offer` containing the basename, file size, and SHA-256 digest.
2. The receiver asks the user and replies with `accept` or `reject`.
3. The sender streams the file in 64 KiB chunks.
4. The receiver verifies the digest and atomically moves the temporary file to its final name.

No part of the runtime protocol sends file data to the internet or a cloud service.

## Security and privacy

- The receiver never auto-accepts an incoming file. Every offer requires a user decision.
- The receiver extracts only the basename and rejects path traversal patterns, control characters, and unsafe Windows names.
- The default maximum file size is 10 GiB. Change the limit from the settings menu.
- Connection timeouts prevent a stalled peer from waiting forever.
- Incomplete and checksum-mismatched files remain temporary files and are removed.
- LANSend does not encrypt file contents yet. Use a trusted local network until TLS support is added.

## Firewall ports

Allow these ports on the local network profile of both devices:

| Port | Protocol | Purpose |
| ---: | --- | --- |
| 45870 | UDP | Device discovery |
| 45871 | TCP | File transfer |

If you change a port in `4. Pengaturan`, allow the new port instead. Windows may ask you to allow Python on a network profile. Choose Private only when that network is trusted.

Example UFW rules on Linux:

```bash
sudo ufw allow 45870/udp
sudo ufw allow 45871/tcp
```

Guest WiFi isolation, VPN routing, or a firewall can block peer-to-peer traffic even when both devices use the same access point.

## Testing

Run the complete test suite from the project directory:

```bash
python -m pytest -q
```

The suite covers protocol validation, filename safety, checksum handling, identity persistence, configuration, progress calculations, discovery parsing, and localhost transfer behavior. A restricted environment may skip tests that need to create TCP sockets. The GitHub Actions workflow runs the suite on Python 3.11 and 3.12.

## Troubleshooting

### No devices appear in the discovery list

Check that both devices are on the same LAN, the discovery UDP port is allowed, and guest-network client isolation is disabled. If Zeroconf is blocked, LANSend should fall back to UDP broadcast.

### Discovery works but sending fails

Allow the receiver's TCP transfer port. Check the port shown in the discovery table and confirm that the receiver is still in `Mode terima`.

### The file picker does not open

Enter the full file path manually when prompted. This is the expected path for headless systems or terminals without a graphical display.

## Current limits and roadmap

- Both devices must be reachable on the same local network.
- A transfer cannot resume after a connection is interrupted.
- One transfer targets one receiver at a time.
- File contents are not encrypted in transit yet.

Planned work:

- Resume interrupted transfers.
- Send one file to multiple devices at once.
- Add TLS with self-signed certificates.

## License

LANSend is released under the MIT License. See [LICENSE](LICENSE).
