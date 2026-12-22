# Muse OpenBot

Tambahkan **Muse.ai / Muse Chat** ke daftar model OpenCode, lalu pilih model itu untuk satu agent di OpenBot. Model utama dan provider lain tetap seperti semula.

[Instalasi Windows](docs/windows.md) · [Panduan OpenBot dan agent](docs/openbot.md) · [Contoh pesan](examples/prompt.md) · [Tautan media dan pemecahan masalah](docs/operasi.md)

## Cara kerjanya

OpenCode mengirim chat ke layanan lokal di `127.0.0.1:20233`. Layanan memakai satu sesi Chrome khusus untuk membuka Muse dengan akunmu. Saat gambar atau video tersedia di balasan Muse, layanan mencoba menyimpannya dan menambahkan tautan **Unduh** dan **Lihat** ke chat.

- **Model**  `muse-opencode/muse-chat`. Pilih ini kalau kamu ingin memakai sesi web Muse milikmu. Muse Ember di katalog OpenCode adalah model lain.
- **Masukan**  Teks dan lampiran gambar. **Keluaran**  Teks, termasuk tautan media. Model ini tidak menjalankan perintah terminal atau memakai alat agent secara langsung.
- **Privasi**  Layanan berjalan di komputer sendiri. Isi percakapan, riwayat yang disertakan klien dan lampiran dapat dikirim ke Muse. Gunakan akun sendiri dan hindari data sensitif. Pembuatan konten bisa memakai kuota Muse.
- **Status**  Di macOS, OpenCode 2.6.7 mengenali model dan menerima respons simulasi. Chrome Beta juga berhasil dibuka dengan profil uji kosong. Launcher Windows x64 masih eksperimental. Dependensinya sudah diperiksa, pengujian langsung di Windows masih diperlukan.

**Kalau OpenBot terpasang di komputer lain**, pasang integrasi di komputer tempat OpenCode milik server OpenBot berjalan. Untuk membuka chat dari Windows, kamu cukup memakai klien OpenBot yang terhubung ke server itu. [Cara mengakses hasil media dari perangkat lain](docs/operasi.md#unduh-dari-perangkat-lain).

## Instalasi macOS

Siapkan Git, [uv](https://docs.astral.sh/uv/getting-started/installation/), [OpenCode CLI 2.x](https://opencode.ai/docs/) dan [Google Chrome Beta](https://www.google.com/chrome/beta/). Pasang Chrome Beta di `/Applications` atau `~/Applications` untuk memisahkan Muse dari ikon dan profil Chrome sehari-hari. Jika OpenCode dan uv sudah ada, lewati pemasangan keduanya.

Dengan Homebrew dan npm, kamu bisa memasang komponen yang belum ada.

```sh
brew install uv
npm install -g @opencode/cli
```

### 1. Ambil repo dan uji tanpa akun

```sh
git clone https://github.com/vionaze/muse-openbot.git
cd muse-openbot
./muse-openbot setup
./muse-openbot verify
./muse-openbot test
./muse-openbot browser-test
```

Jika memakai ZIP, ekstrak dulu, masuk ke folder yang berisi `README.md` dan jalankan `chmod +x muse-openbot` bila diperlukan. Mulai dari `setup`. GitHub memerlukan akses baca bila repo privat.

`setup` membuat lingkungan Python 3.12 terpisah. `verify` menguji konfigurasi dan media lokal. `test` menjalankan OpenCode sungguhan dengan respons simulasi di port acak. `browser-test` memakai halaman kosong dan profil sementara. Ketiga tes tidak mengirim prompt ke Muse.

### 2. Login sekali melalui Chrome khusus Muse

```sh
./muse-openbot login
```

Masuk langsung di jendela yang terbuka. Tunggu sampai kolom chat muncul, lalu tekan **Cmd+Q** di Chrome Beta khusus Muse. Tunggu sampai terminal menampilkan `Chat Muse siap`. Jangan salin cookie, kata sandi, atau kode verifikasi ke terminal maupun chat.

### 3. Daftarkan model dan nyalakan layanan

```sh
./muse-openbot configure
./muse-openbot on
./muse-openbot check
opencode models --standalone | grep -F 'muse-opencode/muse-chat'
```

`configure` menambahkan satu [provider OpenCode](https://opencode.ai/docs/providers/) ke konfigurasi global pengguna. Jika ada file JSON atau JSONC, skrip menyimpan cadangan sebelum mengubahnya. Kunci lokal dibuat otomatis di luar repo dan dibaca melalui [referensi file OpenCode](https://opencode.ai/docs/config/). Kalau ada konfigurasi yang bertabrakan, lihat [cara menggabungkan secara manual](docs/operasi.md#konfigurasi-manual).

### 4. Pilih tempat untuk chat

- **OpenBot**  Buka [panduan memilih model dan membuat agent](docs/openbot.md). Jalankan `on` sebelum memulai chat.
- **Terminal**  Dari folder ini, jalankan perintah berikut. Kirim pesan teks singkat ketika siap menggunakan akun Muse.

```sh
./muse-openbot chat
```

## Pemakaian berikutnya

`on` menjaga sesi tetap aktif saat terminal ditutup. Setelah komputer dinyalakan ulang, masuk ke folder repo lalu jalankan `./muse-openbot on` lagi. Gunakan `./muse-openbot check` untuk memeriksa sesi. Gunakan `./muse-openbot off` setelah chat dan unduhan selesai. Login ulang hanya saat sesi sudah kedaluwarsa.

## Asal proyek dan batas penggunaan

Integrasi komunitas ini memakai [Nbill27/muse-opencode pada revisi yang ditentukan](https://github.com/Nbill27/muse-opencode/tree/e276b8bf2acb93a37519816262ff12ee242ac0c4) sebagai dependensi. `requirements.txt` mengunci revisi dan checksum arsipnya. Repo ini menambahkan launcher, pengelolaan profil, konfigurasi OpenCode, dan tautan media untuk OpenBot.

Proyek ini independen dari Muse, Google, OpenCode dan OpenBot. Ikuti [catatan penggunaan proyek sumber](https://github.com/Nbill27/muse-opencode/blob/e276b8bf2acb93a37519816262ff12ee242ac0c4/README.md#18-disclaimer) untuk pembelajaran pribadi. Jangan menjual akses, membagikan sesi, atau menjalankan layanan bagi pihak lain. Perubahan antarmuka Muse bisa memengaruhi login, chat, dan pengambilan media.
