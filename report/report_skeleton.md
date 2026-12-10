# Live Caption: Final Project Report (COMP6822001 Speech Recognition)

> Kerangka, bukan laporan: tidak ada paragraf hasil atau angka. Isi setiap `TODO(student)` dengan data **nyata** dari `eval/results/` dan `user_testing/`.
> TODO(student): tentukan bahasa laporan (Indonesia / English) sebelum menulis prosa.

## 1. Introduction
- Background: kesulitan mahasiswa mencatat sambil mendengarkan dosen (kuliah tatap muka dan Zoom).
- Problem: rumusan masalah yang diselesaikan.
- Target user: mahasiswa yang sulit fokus mencatat sambil mendengarkan.
- Objectives: transkrip real-time, lokal, campuran ID/EN, dapat disimpan dan direview.
- Scope: Chrome/Edge, tab Zoom web client, ASR lokal.
- TODO(student)

## 2. Speech Recognition Fundamentals
- Pipeline: audio → log-Mel spectrogram → encoder-decoder Transformer → teks.
- Selected model and architecture: Whisper (faster-whisper / CTranslate2), ukuran model, alasan memilihnya.
- Local inference: CUDA float16 atau CPU int8, deteksi otomatis (`app/asr/engine.py`).
- Algorithms: rolling buffer, LocalAgreement-2 (confirmed vs partial), VAD Silero, glossary `initial_prompt` (`app/asr/streaming.py`).
- Limitations: halusinasi saat hening/noise, bahasa campuran, audio Zoom terkompresi.
- TODO(student): jelaskan dengan kata sendiri.

## 3. System Design
- Architecture diagram:
```mermaid
flowchart LR
  subgraph Browser["Browser (Chrome/Edge)"]
    A1["getUserMedia<br/>Tatap Muka"] --> W
    A2["getDisplayMedia (audio tab)<br/>Online/Zoom"] --> W
    W["AudioWorklet<br/>16 kHz mono Int16, 0,5 s"] --> S["WebSocket /ws/transcribe"]
    UI["UI: confirmed + partial, latensi,<br/>status, review, unduh"] --- LS[("localStorage")]
  end
  S -->|"PCM"| ST
  subgraph Server["FastAPI (lokal)"]
    ST["StreamingTranscriber<br/>buffer bergulir + gerbang hening"] --> ASR["faster-whisper + Silero VAD<br/>+ glossary prompt"]
    ASR --> LA["LocalAgreement-2<br/>confirmed / partial"]
    LA -->|"trim buffer"| ST
    LA --> J[("sessions/ID.jsonl")]
    EX["/api/export, /api/segments"]
  end
  LA -->|"JSON update + latensi"| UI
  UI -->|"POST words"| EX
```
- Data flow dan audio streaming: frame 0,5 s; Whisper dijalankan ulang tiap ≥ 1 s audio baru; kata yang disepakati dua hipotesis berturut-turut menjadi confirmed.
- Preprocessing: 16 kHz mono Int16, VAD, gerbang hening.
- Inference pipeline dan UI (sertakan screenshot).
- TODO(student)

## 4. Implementation
- Environment dan hardware: salin dari `eval/results/hardware_*.json` (CPU, GPU, RAM, OS, Python).
- Software, libraries, model: versi dari `requirements.txt`.
- Technical decisions: parameter di `config/default.yaml` dan alasannya; masalah yang dipecahkan (lihat AI Usage Log).
- TODO(student)

## 5. Technical Experiment
- Data: jumlah klip, durasi, pembicara, izin rekam, referensi manual.
- Design, baseline, conditions: variabel yang diubah, yang lain tetap.
- Metrics: WER, CER, latensi (mean/median/p95), time-to-first-word, RTF.
- Results: tabel dan grafik dari `eval/results/`.
- Error analysis: contoh `referensi | output | tipe`, istilah teknis, EN vs ID, halusinasi.
- TODO(student): isi dari file hasil, bukan dari ingatan.

## 6. User Testing
- Users: ≥ 5, sesuai target pengguna.
- Procedure, tasks, method: `user_testing/task_scenarios.md`; observasi, kuesioner, wawancara.
- Feedback dan results: keluaran `analyze_responses.py`, lembar observasi, tema komentar.
- TODO(student): hanya dari peserta nyata.

## 7. Discussion
- Gabungkan hasil teknis dan pengguna: strengths, weaknesses, recognition errors, latency, usability, satisfaction, limitations, improvements.
- TODO(student): hubungkan setiap temuan pengguna dengan hasil teknis yang relevan.

## 8. Conclusion
- Jawab objectives di bagian 1 berdasarkan bukti.
- TODO(student)

---
**AI Usage Declaration**
I acknowledge that AI tools were used during the development of this project. I have disclosed the relevant AI tools and their purposes in the AI Usage Log. I remain responsible for the correctness of the application, experimental results, analysis, user testing, and conclusions presented in this report.
