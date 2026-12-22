# Memakai Muse di OpenBot dan agent

Tujuannya adalah memilih **Muse.ai / Muse Chat** hanya untuk agent yang kamu inginkan. Kamu bisa tetap memakai model lain untuk agent coding atau pekerjaan yang memerlukan akses file.

## 1. Cek komputer yang menjalankan OpenBot

Pasang [versi macOS](../README.md#instalasi-macos) atau [versi Windows](windows.md) di komputer dan akun sistem yang menjalankan OpenCode milik OpenBot. Jika kamu hanya membuka chat dari laptop lain, gunakan server yang sudah terhubung. `127.0.0.1` selalu menunjuk ke komputer tempat program yang memanggilnya berjalan.

Pastikan `on` dan `check` berhasil. Di komputer server, `opencode models --standalone` harus menampilkan `muse-opencode/muse-chat`. Bila kamu sudah punya instalasi Muse yang menampilkan ID tersebut, langsung lanjut ke langkah 2. Jangan menyalakan dua layanan pada port yang sama.

## 2. Gunakan agent yang ada

1. Buka chat agent yang ingin memakai Muse, lalu buka pengaturan agent di panel samping.
2. Di **Agent model**, pilih **OpenCode**. Cari **Muse Chat** di daftar model. Jika daftar menampilkan nama provider, pilih **Muse.ai / Muse Chat**.
3. Pastikan ID modelnya `muse-opencode/muse-chat`. Entri **Muse Ember** memakai jalur berbeda.
4. Mulai chat baru dengan agent tersebut. Coba satu pesan singkat bila kamu siap menggunakan kuota.

> Balas persis “Muse siap”. Cukup teks, tanpa membuat gambar atau video.

Jika provider OpenCode belum tersedia, admin server dapat memeriksa **Server settings → Providers → OpenCode**. Kalau model muncul di terminal tetapi belum muncul di panel, [cek konfigurasi yang dipakai server](operasi.md#model-belum-muncul). Chat baru membantu memisahkan riwayat lama dari percakapan Muse.

## 3. Atau buat agent khusus

Kirim pesan ini ke agent pengelola OpenBot yang punya izin membuat agent.

> Buat satu agent bernama MUSE AI kalau belum ada. Cek dulu apakah provider OpenCode menampilkan model muse-opencode/muse-chat. Kalau sudah muncul, pakai model itu hanya untuk MUSE AI. Kalau nama agent sudah ada, laporkan model yang dipakai dulu tanpa mengganti pengaturannya. Jangan kirim prompt ke Muse atau membuat media saat setup.

Untuk otomasi OpenBot, cek daftar model dari provider `opencode` terlebih dahulu. Dua nilai untuk pemilihan model adalah berikut ini. Ini potongan pengaturan agent, terpisah dari file konfigurasi provider OpenCode.

```json
{
  "provider": "opencode",
  "model": "muse-opencode/muse-chat"
}
```

Model memakai antarmuka chat web. Kemampuan menjalankan alat dinonaktifkan. Untuk instruksi yang penting, tulis langsung di pesan pengguna. Integrasi sumber menyaring instruksi sistem dan developer. Tugas seperti mengelola file proyek, memasang aplikasi, dan mengirim lampiran OpenBot sebaiknya dilakukan oleh agent yang punya alat tersebut.

## 4. Ambil gambar atau video di chat

Mulai dengan [contoh pesan](../examples/prompt.md). Gambar dan video bisa memakai kredit akun Muse. Jika media tersedia, cari **Unduh**, **Lihat**, atau **Buka di Muse** di akhir balasan. Tautan bisa muncul sesudah teks selesai. File tersimpan di komputer server.

Jika Muse sudah merender tetapi tautan belum muncul, buka **Buka di Muse** dan salin URL thread. Kirim satu baris di chat agent. Ganti `<ID-THREAD>` dengan ID dari URL asli.

```text
ambil hasil muse https://muse.ai/thread/<ID-THREAD>
```

Perintah ini membaca kartu media pada balasan terakhir di thread tadi. Ia tidak mengirim perintah render ulang ke Muse. Bila hasil belum siap, tunggu sampai terlihat di Muse lalu ambil lagi. Jika tautan lokal gagal dibuka di ponsel atau laptop lain, baca [akses dari perangkat lain](operasi.md#unduh-dari-perangkat-lain).

## 5. Minta agent coding membantu pemasangan

Pakai agent yang punya akses terminal di komputer server. Mulai dengan pesan berikut dan sertakan akses baca ke repo bila diperlukan.

> Pasang https://github.com/vionaze/muse-openbot di komputer yang menjalankan OpenCode untuk OpenBot. Baca README dan pilih petunjuk sesuai sistem operasi. Periksa apakah muse-opencode/muse-chat sudah ada dan apakah port 20233 sedang dipakai. Pertahankan provider dan model lain. Jalankan setup, verify, test dan browser-test. Jika semua lolos, buka login khusus Muse dan beri aku waktu masuk sendiri. Setelah login berhasil jalankan configure, on, check dan cek daftar model OpenCode serta OpenBot. Jika ada konflik konfigurasi, jelaskan perbedaannya tanpa menimpa file lama. Jangan salin kredensial, membuka akses LAN, mengganti model utama, atau mengirim prompt berbayar.

Untuk kembali ke model sebelumnya, pilih model lama di **Agent model**. Jika agent lain masih memakai Muse, biarkan layanan tetap menyala.
