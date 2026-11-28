# LANSend

LANSend adalah alat Python untuk mengirim dan menerima file langsung antar perangkat Linux dan Windows yang berada di jaringan WiFi atau LAN yang sama. Program berjalan dari terminal, tidak membutuhkan akun, server cloud, USB, atau koneksi internet.

## Instalasi

LANSend membutuhkan Python 3.11 atau yang lebih baru.

```bash
python -m venv .venv
```

Aktifkan virtual environment:

```bash
# Linux atau macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install dependensi:

```bash
python -m pip install -r requirements.txt
```

Paket `rich` dipakai untuk menu dan progress bar. `zeroconf` dipakai sebagai discovery mDNS dan LANSend akan tetap memiliki fallback UDP broadcast bila backend itu tidak tersedia atau tidak dapat dipakai.

## Menjalankan LANSend

Jalankan pada setiap perangkat:

```bash
python main.py
```

Nama aplikasi dan perintahnya adalah `lansend`. Entry point utama proyek tetap `python main.py` agar dapat dijalankan tanpa instalasi paket sebagai aplikasi.

### Contoh kirim file antar dua perangkat

1. Pastikan kedua perangkat terhubung ke WiFi atau switch LAN yang sama.
2. Pada device A, jalankan LANSend lalu pilih `3. Mode terima`.
3. Device A menunggu koneksi di port transfer dan meminta konfirmasi ketika sebuah file ditawarkan.
4. Pada device B, pilih `1. Cari device lain di jaringan`.
5. Pilih `2. Kirim file ke device`, lalu pilih device A.
6. Pilih file lewat dialog atau masukkan path file secara manual.
7. Device A menampilkan nama pengirim, nama file, dan ukurannya. Pilih konfirmasi untuk menerima.
8. Kedua sisi menampilkan progress. Setelah selesai, device A memeriksa SHA-256 dan menyimpan file ke folder tujuan.

Menu `4. Pengaturan` mengubah nama device, folder simpan, port transfer, port discovery, dan batas ukuran file. Pengaturan tersimpan di folder konfigurasi pengguna. Menu `5. Keluar` menghentikan responder discovery sebelum proses berakhir.

## Discovery dan protokol

LANSend menggunakan dua jalur discovery:

- UDP broadcast mengirim JSON `discover` ke jaringan lokal dan menunggu balasan `device`.
- Zeroconf mengumumkan service mDNS `_lansend._tcp.local.` dengan metadata device dan port transfer. Browser mDNS dipakai lebih dulu bila paket tersedia, lalu UDP menjadi fallback.

Handshake transfer memakai satu objek JSON per baris melalui TCP. Sender mengirim `offer` berisi nama file, ukuran, dan SHA-256. Receiver mengirim `accept` atau `reject` setelah konfirmasi pengguna. Data file kemudian dikirim dalam chunk 64 KiB. Receiver menghitung SHA-256 dari file sementara dan baru memindahkannya ke nama akhir setelah checksum cocok.

## Keamanan dan privasi

- Receiver selalu meminta konfirmasi manual. File yang masuk tidak pernah diterima otomatis.
- Receiver hanya memakai basename dari nama file dan menolak karakter atau nama yang berisiko path traversal.
- Batas ukuran file default adalah 10 GiB dan dapat diubah dari pengaturan.
- Koneksi memakai timeout. File yang belum selesai atau checksum-nya salah dihapus dari file sementara.
- Program hanya membuka UDP/TCP pada jaringan lokal. Tidak ada upload HTTP, cloud storage, atau layanan internet.
- LANSend belum mengenkripsi isi file. Siapa pun yang dapat mengamati jaringan lokal berpotensi melihat traffic, sehingga gunakan jaringan yang dipercaya. TLS self-signed ada di roadmap.

### Port firewall

Port default yang perlu diizinkan pada profil jaringan lokal:

- UDP `45870` untuk discovery.
- TCP `45871` untuk transfer file.

Jika port diubah lewat menu pengaturan, izinkan port baru pada kedua perangkat. Pada Windows pilih profil jaringan Private ketika membuat aturan firewall. Contoh Linux dengan UFW:

```bash
sudo ufw allow 45870/udp
sudo ufw allow 45871/tcp
```

Firewall, isolasi client WiFi, VPN, atau jaringan tamu dapat memblokir broadcast, mDNS, atau koneksi antar perangkat meskipun keduanya memakai access point yang sama.

## Testing

Jalankan unit test dan test logic inti:

```bash
python -m pytest -q
```

Test transfer localhost memakai socket TCP sungguhan dan dapat dilewati pada environment yang melarang pembuatan socket. CI menjalankannya pada Python 3.11 dan 3.12.

## Batasan saat ini

- Kedua perangkat harus dapat saling menjangkau pada jaringan lokal yang sama.
- Firewall atau fitur client isolation pada access point dapat menghalangi discovery dan transfer.
- Transfer belum dapat dilanjutkan setelah koneksi terputus.
- Transfer belum menyediakan enkripsi transport.

## Roadmap

- Resume transfer yang terputus.
- Mengirim satu file ke banyak device sekaligus.
- Enkripsi TLS dengan sertifikat self-signed.

## Lisensi

LANSend dirilis di bawah lisensi MIT. Lihat [LICENSE](LICENSE).
