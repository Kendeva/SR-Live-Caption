# Evaluasi teknis

Semua skrip **menolak berjalan (exit 2)** jika data asli belum ada. Tidak ada audio, referensi, atau angka palsu yang dibuat.

## 1. Rekam audio (secara etis)
- Minta izin tertulis/lisan dosen sebelum merekam. Jangan merekam teman tanpa izin.
- Klip pendek 1–3 menit per kondisi. Simpan sebagai WAV/MP3/M4A di `eval/data/`.
- Catat kondisi rekaman: mic laptop di kelas, rekaman Zoom via tab-capture, pembicara lain, kecepatan bicara, dll.
- Untuk kondisi Zoom: putar/ikuti kuliah online di Zoom web client, aktifkan mode "Online / Zoom" di aplikasi, dan rekam audio yang sama untuk dibandingkan dengan rekaman mic.

## 2. Tulis referensi **manual**
- Untuk setiap `clip01.wav` buat `clip01.txt` di folder yang sama. Dengarkan dan ketik apa yang benar-benar diucapkan.
- Jangan menyalin dari output sistem, dan jangan memakai AI untuk membuat referensi.
- Tulis istilah teknis seperti yang diharapkan keluar dari sistem (mis. `backpropagation`, bukan `back propagation`). Angka ditulis konsisten (normalisasi tidak mengubah angka ↔ kata).
- Normalisasi (`normalize.py`) diterapkan sama pada referensi dan hipotesis: huruf kecil, tanda baca dibuang, spasi dirapikan.

## 3. `eval/data/conditions.csv`
```
file,condition,language,use_glossary,model_size
clip01.wav,baseline_clean_mic,auto,1,
clip02.wav,zoom_tab_capture,auto,1,
clip01.wav,baseline_noglossary,auto,0,
```
Kolom `language` (id/en/auto), `use_glossary` (1/0), `model_size` (kosong = otomatis) boleh dikosongkan. Label kondisi yang didukung secara konvensi: `baseline_clean_mic`, `zoom_tab_capture`, `classroom_noise`, `different_speaker`, `speaking_speed`, `lang_id_vs_auto`, `with_vs_without_glossary`, `model_size`. Minimal: baseline + satu kondisi eksperimen.

## 4. Jalankan (dari root repo)
```
.venv\Scripts\python -m eval.run_offline_wer       # WER/CER offline, per file & kondisi
.venv\Scripts\python -m eval.run_streaming_eval    # pipeline streaming asli, real-time (selama durasi audio)
.venv\Scripts\python -m eval.error_analysis        # S/D/I, contoh error, technical-term error rate
```
Output di `eval/results/` (jangan diedit tangan): `offline_wer.csv`, `streaming_eval.csv`, `streaming_latencies.csv`, `streaming_log__*.csv` (satu baris per update), `hyp_*.txt` (hipotesis sistem), `error_summary.csv`, `error_examples.csv`, grafik `.png`, `hardware_*.json` (spesifikasi mesin untuk laporan).

## Definisi metrik
- **WER** = (S + D + I) / N pada teks ternormalisasi (`jiwer`). **CER** sama pada karakter.
- **Latensi confirmed** (`lat_*`, per kata) = waktu kata terkonfirmasi ditampilkan − waktu chunk audio yang memuat akhir kata itu tiba. Dengan chunk 0,5 s, di mikrofon asli tambahkan sampai ±0,5 s buffering browser.
- **Latensi partial** (`partial_lat_*`, per update) = waktu teks partial tampil − tiba-nya chunk audio yang memuat kata terakhirnya. Biasanya lebih kecil dari latensi confirmed.
- **Time-to-first-word** = waktu teks pertama (partial/confirmed) tampil − awal kata pertama diucapkan.
- **RTF** = total waktu decode / durasi audio (< 1 berarti lebih cepat dari real-time).
- **Technical-term error rate** = token referensi yang ada di `config/glossary.txt` dan salah / total token tersebut. Tag "english" memakai glossary + kata-kata di bawah baris `# english-only` pada `config/glossary.txt` (heuristik: perluas daftar itu dengan istilah Inggris yang benar-benar muncul di klipmu).
- Tag `possible_hallucination` = sisipan ≥ 4 kata beruntun; periksa manual sebelum menyebutnya halusinasi di laporan.
