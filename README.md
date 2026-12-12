# Chatbot WhatsApp Kesehatan Denkes (Tanpa Meta Developer)

Sistem informasi kesehatan siswa berbasis **Python + FastAPI + SQLite + Gemini API (`google-genai`) + `neonize` (Scan QR WhatsApp)** untuk petugas **Denkes** dan orang tua murid:
1. **Tanpa akun Meta Developer & tanpa `ngrok`** — bot terhubung langsung ke WhatsApp melalui **Scan QR Code** di browser (`http://localhost:8000/denkes`) atau terminal.
2. **Petugas Denkes** menginput update kesehatan harian siswa serta dapat **memfilter & mengekspor laporan harian sesuai tanggal ke CSV/Excel** langsung dari halaman web **`/denkes`**.
3. **Mode Khusus Kesehatan** — Bot melayani dua hal saja: (a) cek kondisi kesehatan siswa dari data resmi Denkes, dan (b) tanya-jawab edukasi seputar dunia kesehatan umum tanpa wajib NIM. Pertanyaan di luar dunia kesehatan (politik, olahraga, coding, hiburan, dll.) ditolak dengan sopan.
4. **Deteksi Identitas Bebas** — orang tua bisa langsung menyebut **nama siswa** (*"Suhu Budi berapa?"*), **NIM/NIS** (*"2026001"*), atau **nama orang tua** (*"Saya Bapak Hendra, anak saya gimana?"*). Jika ada nama yang mirip, bot otomatis meminta NIM agar tidak tertukar.
5. **Optimasi Respon Cepat** — pertanyaan umum (**suhu, keluhan, obat/tindakan, petugas, riwayat, `/status`**) langsung dijawab **instan dari SQLite tanpa menunggu AI**, disertai indikator *"sedang mengetik..."*, pemrosesan paralel, dan model latensi rendah `gemini-3.5-flash-lite` (`GEMINI_THINKING_BUDGET=-1`, `GEMINI_MAX_OUTPUT_TOKENS=180`) untuk pertanyaan terbuka.
6. **Mode Aman WA Pribadi (`WA_SAFE_MODE=true`)** — chat biasa dari teman/keluarga diabaikan total; bot hanya membalas jika pesan menyebut nama siswa/orang tua/NIM terdaftar atau kata pemicu (`!denkes`, `cek`, `nim`, `nis`, `tanya`), plus opsi filter nomor `WA_ALLOWED_NUMBERS`.

## 1. Pengaturan `.env`

Salin `.env.example` menjadi `.env` (jika belum ada):

```powershell
Copy-Item .env.example .env
```

Pengaturan penting di `.env`:
- `GEMINI_API_KEY`: API key Google AI Studio.
- `GEMINI_MODEL`: Default `gemini-3.5-flash-lite` (latensi terendah).
- `GEMINI_MAX_OUTPUT_TOKENS`: Batas panjang balasan AI (default `180`).
- `GEMINI_THINKING_BUDGET`: Default `-1` agar kompatibel dengan `gemini-3.5-flash-lite` (`-1` = nonaktif).
- `WA_SAFE_MODE`: `true` agar chat pribadi teman/keluarga tidak ikut dibalas saat trial di WA pribadi.
- `WA_ALLOWED_NUMBERS`: Opsional, isi nomor tertentu (misal `081234567890` atau `6281234567890`) jika ingin membatasi bot hanya merespons nomor uji coba tersebut.
- `WA_GROUP_TRIGGER`: Pemicu di grup (default `!denkes`).

## 2. Cara Menjalankan (Portal Denkes + Bot WhatsApp)

```powershell
.\.venv\Scripts\python.exe run_all.py
```

Setelah dijalankan:
1. Buka browser ke **`http://localhost:8000/denkes`**.
2. Scan **QR Code** yang muncul di bagian atas halaman menggunakan WhatsApp HP (**Perangkat Tertaut → Tautkan Perangkat**).
3. Tunggu sampai status berubah hijau: **"Terhubung ke WhatsApp — Bot Aktif!"**.

## 3. Data Contoh Uji Coba

Data siswa bawaan di SQLite:
- **Ahmad Fauzan** — NIM/NIS: `2026001` | Orang Tua: `Bapak Hendra`
- **Budi Santoso** — NIM/NIS: `2026002` | Orang Tua: `Ibu Sari`

Cara tes di WhatsApp (atau lewat Simulator Chat di `/denkes`):
1. Tanya langsung bebas: **`Suhu Budi berapa?`**, **`2026001`**, atau **`tanya cara meredakan demam ringan?`** (di WA pribadi dengan `WA_SAFE_MODE=true`, awali pertanyaan kesehatan umum dengan `tanya ` atau `!denkes `).
2. Tambah **Update Kesehatan Harian** baru di `http://localhost:8000/denkes`.
3. Tanya pertanyaan lanjutan (*"Obatnya apa?"*, *"/status"*, atau *"Apakah anak saya perlu dijenguk besok?"*).
4. Ketik **`/keluar`** atau **`/reset`** untuk mengakhiri sesi.

## 4. Menjalankan Unit Test

```powershell
.\.venv\Scripts\python.exe -m unittest test_app.py -v
```

## 5. Deploy 24 Jam ke Railway (`railway.com`)

1. Buka [Railway](https://railway.com) → **New Project → Deploy from GitHub Repo** → pilih **`finnartorias/Chat_Bot_WA`**.
2. Masuk ke tab **Settings / Volumes** → **Add Volume** dengan **Mount Path:** `/data` *(agar database Denkes dan sesi login QR WhatsApp tetap tersimpan saat restart)*.
3. Masuk ke tab **Variables** lalu tambahkan:
   - `GEMINI_API_KEY` = *(API key Gemini Anda)*
   - `DENKES_DB_PATH` = `/data/denkes.db`
   - `WA_SESSION_DB` = `/data/wa_session.db`
   - `WA_SAFE_MODE` = `false`
4. Di tab **Settings → Networking**, klik **Generate Domain** untuk mendapatkan URL publik.
5. Buka `https://<domain-railway-anda>/denkes`, lalu **scan QR Code** WhatsApp satu kali dari browser. Bot & Portal Denkes langsung online 24 jam.
