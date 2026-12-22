# Memakai Muse dari Windows

**Sudah punya server OpenBot di Mac yang menjalankan Muse?** Buka chat agent dari Windows. Ikuti [panduan OpenBot](openbot.md) dan aktifkan [tautan jaringan lokal](operasi.md#unduh-dari-perangkat-lain) di Mac bila perlu mengunduh media. Langkah di bawah hanya diperlukan jika Windows sendiri yang menjalankan OpenCode dan layanan Muse.

## Instalasi Windows x64

Jalur Windows masih eksperimental. Daftar paket Python 3.12 untuk Windows x64 sudah diperiksa dari macOS. Perintah di bawah disediakan agar kamu dapat menguji Chrome, OpenCode, dan login secara terpisah di Windows. Jalankan di PowerShell Windows biasa, dengan akun pengguna yang sama dengan OpenCode. Gunakan lingkungan Windows asli untuk langkah ini. WSL mempunyai profil, direktori, dan instalasi OpenCode sendiri.

### 1. Siapkan aplikasi

Pasang [Git untuk Windows](https://git-scm.com/download/win), [uv](https://docs.astral.sh/uv/getting-started/installation/), [OpenCode CLI 2.x](https://opencode.ai/docs/) dan [Chrome Beta](https://www.google.com/chrome/beta/) atau Google Chrome. Launcher mencari Chrome Beta lebih dulu dan memeriksa tanda tangan Google. Ia memakai folder profil tersendiri.

Kalau belum ada uv, jalankan ini lalu buka ulang PowerShell.

```powershell
winget install --id=astral-sh.uv -e
```

Untuk OpenCode, gunakan paket Windows resmi atau jalankan perintah berikut jika Node.js dan npm sudah tersedia.

```powershell
npm.cmd install -g @opencode/cli
```

Pastikan alatnya terdeteksi. Jika PowerShell membatasi file `.ps1` dari npm, gunakan `opencode.cmd` untuk perintah OpenCode atau panggil dari `cmd.exe`. Kamu tidak perlu menonaktifkan kebijakan keamanan Windows.

```powershell
git --version
uv --version
cmd.exe /d /c "opencode --version"
```

### 2. Ambil kode dan uji sebelum login

```powershell
git clone https://github.com/vionaze/muse-openbot.git
Set-Location muse-openbot
.\muse-openbot.cmd setup
.\muse-openbot.cmd verify
.\muse-openbot.cmd test
.\muse-openbot.cmd browser-test
```

Jika memakai ZIP, ekstrak lalu buka PowerShell di folder yang berisi `muse-openbot.cmd`. Mulai dari `setup`. Tunggu setiap perintah selesai dan periksa hasilnya sebelum lanjut.

| Perintah | Tanda berhasil |
| --- | --- |
| `verify` | Rangkaian tes lokal selesai dengan `OK` |
| `test` | `OpenCode -> muse-chat -> respons simulasi OK` |
| `browser-test` | Chrome khusus dan tab kosong berhasil dibuka, lalu ditutup |

Bila gagal, cek versi OpenCode, lokasi Chrome dan hasil verifikasi tanda tangannya. Jangan hapus profil atau matikan seluruh proses Chrome.

### 3. Masuk ke Muse

```powershell
.\muse-openbot.cmd login
```

Login sendiri di jendela Chrome khusus. Setelah kolom chat Muse muncul, tutup jendela itu dengan **Alt+F4**. Tunggu terminal menampilkan `Chat Muse siap`. Jangan tutup PowerShell di tengah proses.

### 4. Tambahkan model ke OpenCode

```powershell
.\muse-openbot.cmd configure
.\muse-openbot.cmd on
.\muse-openbot.cmd check
cmd.exe /d /c "opencode models --standalone" | Select-String -SimpleMatch "muse-opencode/muse-chat"
```

Targetnya satu baris berisi `muse-opencode/muse-chat`. Lanjutkan ke [pengaturan agent OpenBot](openbot.md) atau buka percakapan terminal.

```powershell
.\muse-openbot.cmd chat
```

### 5. Pakai lagi besok

Setelah restart, buka folder repo dan jalankan `.\muse-openbot.cmd on`. Gunakan `.\muse-openbot.cmd off` setelah chat dan unduhan selesai. Jika sesi kedaluwarsa, jalankan `off`, `login` lalu `on`.

Data aplikasi ada di `%LOCALAPPDATA%\MuseOpenBot`. Konfigurasi OpenCode biasanya ada di `%USERPROFILE%\.config\opencode`. Jika ada dua instalasi OpenCode, pastikan versi yang dipakai OpenBot juga melihat model tersebut. [Petunjuk pemecahan masalah](operasi.md).
