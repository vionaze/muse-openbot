# Operasi dan pemecahan masalah

Jalankan dari folder repo. Gunakan awalan `./muse-openbot` di macOS atau `.\muse-openbot.cmd` di Windows.

| Perintah | Fungsi |
| --- | --- |
| `setup` | Menyiapkan lingkungan Python terpisah dengan uv |
| `verify` | Menguji konfigurasi, penyimpanan, dan tautan dengan data contoh |
| `test` | Menguji OpenCode dengan balasan simulasi di port sementara |
| `browser-test` | Menjalankan Chrome khusus dengan profil kosong sementara |
| `login` | Membuka login interaktif dan memeriksa kolom chat setelah Chrome ditutup |
| `configure` | Menambahkan Muse Chat ke konfigurasi pengguna |
| `snippet` | Menampilkan potongan konfigurasi dengan referensi ke file kunci |
| `on` | Menjalankan layanan di latar belakang sampai dihentikan atau komputer dimatikan |
| `check` | Memeriksa akses chat tanpa mengirim prompt. Jika layanan mati, pemeriksaan ini bersifat sementara |
| `chat` | Menjalankan OpenCode Mini dengan Muse Chat saat layanan aktif |
| `off` | Meminta layanan berhenti. Tunggu jika ada chat aktif |

## Model belum muncul

1. Jalankan `check` lalu `opencode models --standalone`. Cari `muse-opencode/muse-chat`.
2. Bila model belum ada, cek lokasi yang dicetak `configure` dan jalankan `snippet`. Periksa `enabled_providers` dan `disabled_providers`. Ingat bahwa konfigurasi proyek bisa menimpa konfigurasi global.
3. Bila sudah ada di terminal, pastikan server OpenBot memakai pengguna, lokasi konfigurasi, dan instalasi OpenCode yang sama. Selesaikan pekerjaan aktif terlebih dulu, lalu gunakan `opencode reload` pada instance yang dipakai bila perlu. Buka lagi daftar **Agent model** di OpenBot.
4. Jika 401 muncul, cek apakah `options.apiKey` mengacu pada file kunci dari instalasi yang sedang menyala. Jangan kirim isi file untuk debugging.

## Konfigurasi manual

`configure` mendukung satu file `opencode.json` atau `opencode.jsonc` di folder konfigurasi pengguna. Jika keduanya tersedia, file adalah symlink, atau ada lokasi konfigurasi khusus, skrip akan berhenti. Provider lama dengan nama yang sama dan pengaturan berbeda juga dibiarkan utuh.

1. Jalankan `login` terlebih dahulu agar kunci lokal tersedia. Minta `snippet` untuk konfigurasi yang sesuai dengan lokasi instalasimu.
2. Cadangkan file aktif. Gabungkan entri `muse-opencode` ke dalam objek `provider` yang sudah ada. Jika belum ada objek tersebut, salin objek `provider`. Jangan menambahkan dua kunci `provider`. Pertahankan nilai `model` lama.
3. Jika `muse-opencode` sudah ada, bandingkan dahulu. Gunakan layanan yang sudah berfungsi bila memungkinkan. Jangan mengubah filter keamanan milik organisasi.
4. Jalankan `on` dan cek daftar model.

## Profil terkunci atau login kedaluwarsa

Tunggu chat selesai, lalu jalankan `off`. Tutup jendela login khusus Muse. Di macOS, keluar dari Chrome Beta khusus Muse dengan Cmd+Q. Di Windows, tutup jendela profil khusus. Jalankan `login` lalu `on` lagi. Jangan menghapus kunci profil atau menghentikan seluruh proses Chrome.

Jika port `20233` sudah dipakai integrasi lain, identifikasi layanannya terlebih dahulu. Gunakan instalasi lama yang masih berfungsi atau matikan melalui perintah resmi instalasi tersebut setelah pekerjaannya selesai. Jangan menjalankan dua salinan bersamaan.

## Unduh dari perangkat lain

Secara bawaan, tautan `127.0.0.1` hanya bekerja di komputer server. Dari perangkat lain, pilihan paling sederhana adalah memakai **Buka di Muse** dengan akun yang sama. Alternatifnya, jalankan server media di alamat IPv4 jaringan pribadi yang kamu percayai. API chat tetap terikat ke `127.0.0.1:20233`.

Contoh berikut memakai alamat contoh `192.168.50.11/24`. Ganti dengan IPv4 komputer server dan panjang prefix jaringan yang sebenarnya. Di Windows, lihat `Get-NetIPAddress -AddressFamily IPv4`. Di macOS, lihat alamat IP dan subnet mask pada detail jaringan. Mask `255.255.255.0` setara dengan `/24`.

macOS

```sh
./muse-openbot off
./muse-openbot on --lan 192.168.50.11/24
```

Windows

```powershell
.\muse-openbot.cmd off
.\muse-openbot.cmd on --lan 192.168.50.11/24
```

- Gunakan jaringan lokal tepercaya. Server media memakai HTTP tanpa enkripsi di port `20234`. Orang di subnet tersebut yang memegang tautan bisa membuka file. Hindari jaringan publik dan jangan meneruskan port ke internet.
- Akses jaringan hanya menerima alamat IPv4 privat berprefix `/16` sampai `/30`. Jika firewall membatasi akses, pertahankan kebijakan perangkat dan gunakan **Buka di Muse**.
- Tautan berlaku 24 jam sejak dibuat, selama layanan menyala dengan alamat yang cocok. Setelah ganti mode atau alamat, [minta tautan baru lewat chat](openbot.md#4-ambil-gambar-atau-video-di-chat). File lokal tetap ada setelah tautan kedaluwarsa.
- Untuk kembali ke mode lokal, jalankan `off` lalu `on` tanpa opsi LAN. Jika unduhan tidak muncul, periksa hasil asli di Muse sebelum meminta pembuatan ulang.

## Data dan pencopotan

| Data | macOS | Windows |
| --- | --- | --- |
| Folder aplikasi | `~/.local/share/muse-openbot` | `%LOCALAPPDATA%\MuseOpenBot` |
| Konfigurasi standar | `~/.config/opencode` | `%USERPROFILE%\.config\opencode` |

Di folder aplikasi, `chrome-muse` berisi profil pribadi, `data/api_key` menyimpan kunci lokal, dan `media` menyimpan hasil. Jangan mengunggah folder ini atau cadangan konfigurasi ke GitHub. Nama file dan URL hasil juga bisa bersifat pribadi.

Untuk mencopot, ganti agent ke model lain, hentikan layanan, lalu hapus hanya entri `provider.muse-opencode` dari konfigurasi yang kamu tambahkan. Periksa perubahan lain sebelum memulihkan cadangan. Simpan hasil media yang dibutuhkan sebelum menghapus folder aplikasi atau repo. Menghapus profil lokal akan mengharuskan login ulang.
