# Open items terhadap brief

Status per 10 Desember 2026. Dokumen ini mencatat apa yang masih kurang dibanding brief proyek (Definition of Done, bagian 8). Isinya hanya status pekerjaan, bukan hasil eksperimen: tidak ada angka WER, latensi, atau tanggapan pengguna di sini karena datanya belum ada.

## Ringkasan
Kode, alat evaluasi, kit user testing, dan kerangka laporan sudah tersedia. Yang tersisa hampir seluruhnya membutuhkan data atau tindakan nyata: rekaman kuliah, referensi tulisan tangan, uji dengan perangkat sungguhan, dan peserta user testing.

## A. Belum terpenuhi (membutuhkan data atau tindakan nyata)
1. **Evaluasi WER pada rekaman asli.** `eval/data/` masih kosong. Diperlukan klip kuliah 1–3 menit (dengan izin dosen), referensi yang diketik tangan, dan `eval/data/conditions.csv`, lalu `run_offline_wer`, `run_streaming_eval`, dan `error_analysis` dijalankan. Syarat brief: satu kondisi baseline dan minimal satu kondisi eksperimen.
2. **Error analysis.** Contoh kesalahan konkret (`reference | output | jenis`) dan tingkat kesalahan istilah teknis baru bisa dibuat setelah butir 1. Contoh halusinasi Whisper pada hening atau noise perlu disimpan untuk bagian ini.
3. **User testing minimal 5 peserta** yang sesuai profil pengguna. Kit sudah lengkap (persetujuan, skenario, kuesioner, lembar observasi, `analyze_responses.py`), tetapi `responses.csv` dan `observation_sheet.csv` masih kosong. Jawaban hanya boleh berasal dari peserta nyata.
4. **Laporan.** `report/report_skeleton.md` masih kerangka dengan penanda `TODO(student)`. Bahasa laporan belum ditentukan. Bagian Discussion harus menggabungkan hasil teknis dan hasil user testing. Diagram Mermaid di bagian 3 perlu dirender menjadi gambar.
5. **Log penggunaan AI.** Log disimpan di luar repo dan harus ditinjau serta dikoreksi sebelum dimasukkan ke laporan akhir, bersama teks deklarasi yang sudah ada di akhir skeleton.
6. **Penguasaan materi untuk demo**: cara kerja model, streaming, pengukuran latensi, perhitungan WER, dan setiap bagian kode yang dibantu AI. Bagian "Cara kerja singkat" di README dapat dipakai sebagai bahan.

## B. Sudah dicoba dengan alat uji, belum dengan data atau perangkat nyata
- **Mikrofon laptop dan tab Zoom/YouTube sungguhan** belum diuji. Pengujian otomatis memakai mikrofon palsu (file audio) di Edge headless. Ini juga acceptance Phase 3; langkahnya ada di README, bagian "Uji manual sebelum demo".
- **Latensi dan RTF pada suara asli** belum diukur. Angka yang ada berasal dari audio TTS (`tests/SANITY_ONLY_*.wav`) dan tidak boleh dipakai sebagai hasil di laporan.
- **Sesi 60 menit** baru diuji lewat replay dengan kecepatan 6×, belum dengan waktu nyata dan mikrofon.
- **macOS dan Linux** belum diuji; hanya Windows.
- Yang sudah terverifikasi: 25 tes unit lulus (4 dilewati karena butuh model), halaman terbuka tanpa error konsol, ekspor `.txt`/`.docx`/`.srt`, transkrip pulih setelah reload, dan reconnect setelah server dimatikan lalu dinyalakan.

## C. Berbeda dari brief atau tidak dibuat (keputusan proyek)
- Nama produk "Live Caption" (brief: "Live Caption Kuliah"), dan nama folder repo berbeda dari contoh di brief.
- Log penggunaan AI berada di luar repo, tidak di `report/AI_USAGE_LOG.md`.
- Bahasa `auto` dibatasi ke Indonesia dan Inggris saja, ditambah penjaga halusinasi dan pengecekan Origin WebSocket. Ini tambahan di luar brief.
- Pembanding Vosk (opsional di brief) tidak dibuat.
- Fallback virtual audio cable untuk aplikasi desktop Zoom tidak dibuat; keterbatasan ini tercatat di README.

## D. Urutan yang disarankan
1. Uji manual mikrofon dan tab Zoom/YouTube (butir B).
2. Rekam audio dengan izin dan tulis referensi, lalu jalankan `eval/` (butir A1 dan A2).
3. Lakukan user testing (butir A3).
4. Isi laporan dan tinjau log AI (butir A4 dan A5).
