# Live Caption

**ID:** Transkrip kuliah *real-time* yang berjalan **sepenuhnya lokal** untuk mahasiswa yang sulit fokus mencatat sambil mendengarkan dosen. Mendukung kuliah tatap muka (mikrofon laptop) dan kuliah online (audio tab Chrome, mis. Zoom web client), dengan bahasa campuran Indonesia + Inggris. Dibuat untuk tugas akhir COMP6822001 Speech Recognition (BINUS University).

**EN:** A real-time, fully local lecture captioning web app for students who struggle to take notes while listening. It works with a laptop microphone (in person) or tab audio (online lectures, e.g. the Zoom web client) and handles mixed Indonesian + English speech. No external speech-recognition API is used: the open-source model [faster-whisper](https://github.com/SYSTRAN/faster-whisper) runs on your own machine. The UI is available in Indonesian and English (selector at the top right).

## Fitur / Features
- Teks muncul saat dosen masih bicara: **confirmed** (hitam, stabil) dan **partial** (abu-abu miring, masih bisa berubah). Transkrip dipecah per kalimat dengan waktu mulai di margin; tombol *Ke terbaru* muncul jika kamu menggulir ke atas.
- Indikator rekaman, latensi (detik), status (Idle / Listening / Processing / Error), model dan device di footer. Level suara tampil real-time; jika 10 detik tanpa suara, muncul peringatan (mis. tab Zoom senyap). Panduan langkah di layar mengikuti mode yang dipilih.
- Autosave ke `sessions/*.jsonl` + `localStorage` (aman dari refresh/crash); unduh `.txt` (dengan/tanpa timestamp), `.docx`, `.srt`; *Mode review* dengan pencarian dan timestamp.
- Pilihan ukuran huruf dan tema terang/gelap (tersimpan di browser) untuk laptop di belakang kelas.

## Persyaratan / Requirements
- Python 3.10+ (diuji di 3.12, Windows 11) dan browser **Chrome atau Edge**.
- Opsional: GPU NVIDIA (diuji RTX 5060 8 GB). Tanpa GPU, otomatis memakai CPU `int8`.
- Internet hanya untuk `pip install` dan mengunduh model saat pertama kali jalan. Setelah itu semuanya offline.

## Instalasi / Install
Windows (PowerShell):
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```
macOS / Linux: `python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt` (ganti `.venv\Scripts\python` dengan `.venv/bin/python` pada perintah di bawah).

**GPU NVIDIA (opsional, ±1 GB):** `.venv\Scripts\python -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"` (sama dengan membuka komentar dua baris `nvidia-*` di `requirements.txt`). Di Linux, arahkan juga `LD_LIBRARY_PATH` ke folder `nvidia/cublas/lib` dan `nvidia/cudnn/lib` di dalam `site-packages`. macOS hanya CPU. Jika GPU NVIDIA terdeteksi tetapi library CUDA belum terpasang, aplikasi otomatis jatuh ke CPU (`base`, `int8`) dan mencetak peringatan; info device di footer UI menunjukkan yang dipakai. *Hanya Windows yang sudah diuji; langkah Linux/macOS belum diuji.*

Cek cepat dengan satu file audio (satu baris perintah, mencetak transkrip + info device):
```
.venv\Scripts\python -m app.asr.engine tests\SANITY_ONLY_tts_sample.wav --language en
```
Model diunduh otomatis saat pertama kali (tidak ada di repo).

## Menjalankan / Run
```
.venv\Scripts\python -m app.main
```
Buka **http://localhost:8000** di Chrome/Edge (mikrofon dan berbagi tab butuh `localhost` atau HTTPS). Port dapat diubah dengan env `LCK_PORT`.

| Mode | Cara |
|---|---|
| **Tatap Muka** | Pilih mode itu → *Mulai* → izinkan mikrofon. |
| **Online / Zoom** | Buka Zoom lewat **Zoom web client di tab Chrome** (aplikasi desktop Zoom tidak bisa ditangkap dengan cara ini). Klik *Mulai* → pilih **Chrome Tab** → pilih tab Zoom → centang **Share tab audio**. Jika tab tidak membawa audio, muncul pesan error. |

Pengaturan di `config/default.yaml` atau env: `LCK_MODEL=tiny|base|small|medium` (default `small` di GPU, `base` di CPU) dan `LCK_LANGUAGE=id|en|auto`. Kosakata teknis untuk membantu decoder ada di `config/glossary.txt`.

Latensi di UI = dari chunk audio (0,5 s) diterima server sampai kata terkonfirmasi tampil. Belum termasuk buffering mikrofon di browser (≤ 0,5 s).

## Cara kerja singkat (untuk demo)
- **Streaming:** audio masuk ke *rolling buffer*. Tiap ≥ 1 detik audio baru, Whisper dijalankan ulang pada seluruh buffer dan menghasilkan satu *hipotesis* (kata + timestamp).
- **Confirmed vs partial (LocalAgreement-2):** kata dianggap *confirmed* (stabil) jika dua hipotesis berturut-turut sepakat; sisanya *partial* (abu-abu, masih bisa berubah). Karena itu teks muncul cepat tapi yang sudah hitam tidak lagi berubah.
- **Buffer tidak membengkak:** setelah kata terkonfirmasi, audio sebelum kata terakhir dibuang; jeda bicara ≥ 1 detik mengakhiri kalimat; buffer yang seluruhnya hening dilewati tanpa decode (mengurangi halusinasi); batas keras 25 detik. Jadi latensi tetap stabil di kuliah 90 menit.
- **Bahasa campuran:** `id`, `en`, atau `auto` (auto hanya memilih antara `id` dan `en`, dicek ulang tiap 4 decode); `config/glossary.txt` dipasang sebagai `initial_prompt` agar istilah teknis lebih mudah dikenali.
- **Latensi** = waktu kata tampil − waktu potongan audio yang memuat kata itu tiba (lihat `eval/README.md`). **RTF** = waktu decode / durasi audio. **WER** = (S + D + I) / jumlah kata referensi setelah teks dinormalisasi sama.

## Uji manual sebelum demo
1. Mode Tatap Muka: bicara 30 detik, pastikan teks muncul saat masih bicara dan latensi tampil.
2. Mode Online/Zoom: putar video kuliah di tab Chrome, ikuti petunjuk di layar, pastikan teks muncul. Coba tanpa centang "Share tab audio" untuk melihat pesan error.
3. Berhenti, buka *Mode review*, cari satu kata, unduh `.docx`.
4. Refresh halaman: transkrip harus pulih.

## Perintah lain / Other commands
```
.venv\Scripts\python -m app.asr.streaming file.wav --language id --csv log.csv   # replay real-time + latensi per update
.venv\Scripts\python -m pytest                                                   # unit test
$env:LCK_RUN_MODEL_TESTS=1; .venv\Scripts\python -m pytest                       # + smoke test dengan model (PowerShell)
```

## Evaluasi dan user testing
- `eval/README.md`: cara merekam audio secara etis, menulis referensi manual, dan menjalankan WER / latensi / error analysis. Skrip **menolak berjalan** (exit 2) jika `eval/data/` belum berisi data asli.
- `user_testing/`: persetujuan, skenario tugas, kuesioner, lembar observasi, dan `analyze_responses.py`. Jawaban hanya boleh dari peserta nyata.

## Struktur / Layout
```
app/asr/  engine, streaming, metrics     app/static/  frontend     app/  main.py, export.py
config/   default.yaml, glossary.txt     eval/        skrip evaluasi (+ data/, results/)
tests/    unit test + fixture            user_testing/
```
Berkas `tests/SANITY_ONLY_*.wav` dibuat dengan TTS Windows hanya untuk memastikan mesin berfungsi. **Bukan data evaluasi** dan tidak boleh dipakai sebagai hasil di laporan.

## Privasi & etika / Privacy & ethics
- Audio tidak dikirim ke layanan luar. Transkrip tersimpan di `sessions/` dan browser lokal (tidak di-commit).
- Minta izin dosen sebelum merekam. File audio di `eval/data/` otomatis di-*ignore* git; jangan mempublikasikan rekaman tanpa izin.
- Jangan meng-commit data peserta yang bisa mengidentifikasi orang (pakai kode P01, P02, …).

## Keterbatasan / Limitations
Whisper dapat berhalusinasi pada hening/noise (dikurangi dengan VAD, gerbang hening, batas token per decode, dan aturan konfirmasi dua hipotesis). Audio tab hanya bisa ditangkap di browser Chromium dan hanya dari tab browser: audio aplikasi desktop Zoom tidak bisa ditangkap (pakai Zoom web client; fallback virtual audio cable belum dibuat). Audio Zoom terkompresi sehingga akurasinya bisa berbeda dari mikrofon langsung; perbedaan ini sengaja dijadikan salah satu kondisi eksperimen. Akurasi dan latensi bergantung pada hardware dan ukuran model, jadi angka kinerja harus diukur sendiri (lihat `eval/`).
