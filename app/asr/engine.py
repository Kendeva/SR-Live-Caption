"""faster-whisper wrapper with hardware auto-detection."""
from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # Windows without Developer Mode

ROOT = Path(__file__).resolve().parents[2]


def _add_cuda_dll_dirs() -> None:
    """Make pip-installed cuBLAS/cuDNN DLLs visible to ctranslate2 (Windows needs this).

    Linux: export LD_LIBRARY_PATH to the nvidia/*/lib dirs instead (see README).
    """
    if sys.platform != "win32":
        return
    for base in map(Path, sys.path):
        for pkg in ("cublas", "cudnn"):
            d = base / "nvidia" / pkg / "bin"
            if d.is_dir():
                os.add_dll_directory(str(d))
                os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


_add_cuda_dll_dirs()
import ctranslate2  # noqa: E402  (must come after DLL dirs are registered)
from faster_whisper import WhisperModel  # noqa: E402
from faster_whisper.vad import VadOptions, get_speech_timestamps  # noqa: E402


def load_config() -> dict:
    """config/default.yaml, with env overrides LCK_LANGUAGE and LCK_MODEL."""
    cfg = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    cfg["language"] = os.environ.get("LCK_LANGUAGE", cfg.get("language", "auto"))
    cfg["model_size"] = os.environ.get("LCK_MODEL", cfg.get("model_size"))
    return cfg


ENGLISH_MARKER = "# english-only"


def load_glossary() -> tuple[list[str], list[str]]:
    """Read config/glossary.txt -> (terms, extra_english_words).

    ``terms`` build the decoder's initial_prompt and the "technical term" tag in the error
    analysis. Lines after a ``# english-only`` marker are extra English words used ONLY to tag
    errors as English; other ``#`` lines are comments.
    """
    p = ROOT / "config" / "glossary.txt"
    terms: list[str] = []
    english: list[str] = []
    if not p.exists():
        return terms, english
    target = terms
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.lower().startswith(ENGLISH_MARKER):
            target = english
        elif line and not line.startswith("#"):
            target.append(line)
    return terms, english


def load_glossary_prompt() -> str | None:
    """Comma-separated glossary terms for Whisper's initial_prompt (None if the glossary is empty)."""
    terms, _ = load_glossary()
    return ", ".join(terms) if terms else None


@dataclass
class EngineInfo:
    """What was detected/loaded: shown at startup, in the UI footer and in evaluation logs."""

    device: str
    compute_type: str
    model_size: str
    load_seconds: float

    def __str__(self) -> str:
        return (f"model={self.model_size} device={self.device} "
                f"compute_type={self.compute_type} load={self.load_seconds:.2f}s")


def detect_device() -> tuple[str, str]:
    """CUDA + float16 if ctranslate2 sees an NVIDIA GPU, otherwise CPU + int8."""
    if ctranslate2.get_cuda_device_count() > 0:
        return "cuda", "float16"
    return "cpu", "int8"


def _collapsed(words: list[tuple[float, float, str]]) -> bool:
    """True when most words last < 40 ms: timestamps of a decoding loop, not of speech."""
    return len(words) >= 4 and sum(e - s < 0.04 for s, e, _ in words) > len(words) / 2


class AsrEngine:
    """faster-whisper model with auto device selection (small on GPU, base on CPU by default)."""

    def __init__(self, model_size: str | None = None, device: str | None = None,
                 compute_type: str | None = None) -> None:
        self.cfg = load_config()
        # One GPU/CPU model shared by all websocket sessions: serialize decodes.
        self._lock = threading.Lock()
        auto_dev, auto_ct = detect_device()
        device = device or auto_dev
        compute_type = compute_type or (auto_ct if device == auto_dev else
                                        ("float16" if device == "cuda" else "int8"))
        explicit = model_size or self.cfg["model_size"]
        try:
            self._load(explicit or ("small" if device == "cuda" else "base"), device, compute_type)
            if device == "cuda":
                self._warm_up()  # CUDA libs are only loaded at the first inference, so test it now
        except Exception as e:
            if device != "cuda":
                raise
            print(f"[warn] CUDA is not usable ({e}); falling back to CPU int8. "
                  "For NVIDIA GPUs see the GPU step in the README.", file=sys.stderr)
            self._load(explicit or "base", "cpu", "int8")

    def _load(self, model_size: str, device: str, compute_type: str) -> None:
        """Load the Whisper model and record how long it took."""
        t0 = time.perf_counter()
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)
        self.info = EngineInfo(device, compute_type, model_size, time.perf_counter() - t0)

    def _warm_up(self) -> None:
        """Decode one second of silence so a missing cuBLAS/cuDNN fails here, not mid-lecture."""
        segs, _ = self.model.transcribe(np.zeros(16000, np.float32), language="en", beam_size=1,
                                        without_timestamps=True)
        list(segs)

    def transcribe_words(self, audio: np.ndarray, language: str | None = None,
                         prompt: str | None = None) -> list[tuple[float, float, str]]:
        """Decode a float32 16 kHz buffer; return (start, end, word) relative to buffer start."""
        cfg = self.cfg
        lang = None if language in (None, "auto") else language
        vad = cfg.get("vad", {})
        with self._lock:
            segs, _ = self.model.transcribe(
                audio, language=lang, initial_prompt=prompt, word_timestamps=True,
                beam_size=cfg.get("beam_size", 1),
                vad_filter=vad.get("enabled", True),
                vad_parameters={"min_silence_duration_ms": vad.get("min_silence_ms", 500)},
                condition_on_previous_text=False,
                # No temperature fallback and a token cap proportional to the audio length:
                # without them a near-silent buffer can loop for several seconds (measured
                # 5-8 s stalls on 1 s buffers), which would show up as a latency spike.
                temperature=0.0,
                max_new_tokens=min(440, int(len(audio) / 16000 * cfg.get("max_tokens_per_second", 12)) + 16),
            )
            out: list[tuple[float, float, str]] = []
            for s in segs:
                # Whisper hallucinates on noise: skip segments that look like non-speech.
                if (s.no_speech_prob > cfg.get("no_speech_threshold", 0.6)
                        and s.avg_logprob < cfg.get("min_avg_logprob", -1.0)):
                    continue
                words = [(float(w.start), float(w.end), w.word.strip())
                         for w in s.words or [] if w.word.strip()]
                # Repetition loop ("data data data ..."): Whisper's own compression-ratio test,
                # or word timestamps squeezed to ~0 s (seen on a real laptop mic in a quiet room).
                if (s.compression_ratio > cfg.get("compression_ratio_threshold", 2.4)
                        or _collapsed(words)):
                    continue
                out += words
        return out

    def pick_language(self, audio: np.ndarray, fallback: str | None = None) -> str:
        """Auto mode: choose between Indonesian and English only (lectures are ID/EN).

        Plain auto-detect on a short or noisy buffer can return any of 99 languages
        (a real session came out in Hindi), which then corrupts the transcript.
        """
        vad = self.cfg.get("vad", {})
        use_vad = vad.get("enabled", True)
        opts = VadOptions(min_silence_duration_ms=vad.get("min_silence_ms", 500))
        if use_vad and not get_speech_timestamps(audio, opts):
            return fallback or "id"  # no speech: detection on noise is a coin flip
        try:
            with self._lock:
                _, _, probs = self.model.detect_language(audio, vad_filter=use_vad, vad_parameters=opts)
        except (ValueError, IndexError):  # too short to analyse
            return fallback or "id"
        p = dict(probs)
        if max(p.get("id", 0.0), p.get("en", 0.0)) < 0.2:  # neither: keep what we had
            return fallback or "id"
        return "id" if p.get("id", 0.0) >= p.get("en", 0.0) else "en"

    def transcribe_file(self, path: str, language: str | None = None,
                        initial_prompt: str | None = None) -> str:
        """Offline transcript of a whole audio file (used by the sanity check and offline WER)."""
        lang = language
        if language in (None, "auto"):  # same ID/EN-only rule as the streaming path, so conditions compare fairly
            from app.asr.streaming import load_audio
            lang = self.pick_language(load_audio(path))
        segs, _ = self.model.transcribe(path, language=lang, initial_prompt=initial_prompt,
                                        vad_filter=True)
        return " ".join(s.text.strip() for s in segs)


def main() -> None:
    """One-line sanity check: python -m app.asr.engine file.wav [--language id|en|auto]."""
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--language", default=None)
    a = ap.parse_args()
    cfg = load_config()
    try:
        eng = AsrEngine()
    except Exception as e:  # CUDA libs missing etc: fall back visibly, never silently
        print(f"[warn] GPU init failed ({e}); falling back to CPU int8", file=sys.stderr)
        eng = AsrEngine(device="cpu")
    print(eng.info)
    t0 = time.perf_counter()
    prompt = load_glossary_prompt() if cfg.get("use_glossary_prompt") else None
    text = eng.transcribe_file(a.wav, a.language or cfg["language"], prompt)
    print(f"transcribe_time={time.perf_counter() - t0:.2f}s")
    print("TRANSCRIPT:", text)


if __name__ == "__main__":
    main()
