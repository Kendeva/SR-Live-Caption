"""Decode guards in AsrEngine, tested with a fake Whisper model (no model download)."""
from types import SimpleNamespace as NS
import threading
from pathlib import Path

import numpy as np

from app.asr.engine import AsrEngine
from app.asr.streaming import make_transcriber

AUDIO = np.zeros(16000 * 3, np.float32)


def _seg(words, ratio=1.0, no_speech=0.0, logprob=-0.3):
    return NS(no_speech_prob=no_speech, avg_logprob=logprob, compression_ratio=ratio,
              words=[NS(word=" " + t, start=s, end=e) for s, e, t in words])


def _engine(segments=(), probs=()):
    eng = AsrEngine.__new__(AsrEngine)  # skip model loading
    eng.cfg = {"vad": {"enabled": False}}  # the real VAD would see a silent test buffer
    eng._lock = threading.Lock()
    eng.model = NS(transcribe=lambda *a, **k: (iter(segments), None),
                   detect_language=lambda *a, **k: ("xx", 1.0, list(probs)))
    return eng


def test_repetition_loop_is_dropped():
    loop = _seg([(13.0 + i * 0.001, 13.0 + i * 0.001, "data") for i in range(30)], ratio=6.0)
    speech = _seg([(0.0, 0.4, "hello"), (0.4, 0.9, "world")])
    assert _engine([loop, speech]).transcribe_words(AUDIO) == [(0.0, 0.4, "hello"), (0.4, 0.9, "world")]


def test_collapsed_timestamps_are_dropped_even_with_low_compression_ratio():
    flat = _seg([(5.0, 5.0, w) for w in "a b c d e".split()], ratio=1.0)
    assert _engine([flat]).transcribe_words(AUDIO) == []


def test_real_repeated_words_are_kept():
    ok = _seg([(i * 0.3, i * 0.3 + 0.25, "tes") for i in range(4)])
    assert len(_engine([ok]).transcribe_words(AUDIO)) == 4


def test_pick_language_only_returns_id_or_en():
    hindi = [("hi", 0.7), ("id", 0.2), ("en", 0.1)]
    assert _engine(probs=hindi).pick_language(AUDIO) == "id"
    assert _engine(probs=[("en", 0.8), ("id", 0.1)]).pick_language(AUDIO) == "en"
    assert _engine(probs=[("hi", 0.95), ("id", 0.02), ("en", 0.01)]).pick_language(AUDIO, "en") == "en"


def test_pick_language_survives_detector_failure():
    eng = _engine()
    eng.model.detect_language = lambda *a, **k: (_ for _ in ()).throw(ValueError("no speech"))
    assert eng.pick_language(AUDIO) == "id"
    assert eng.pick_language(AUDIO, "en") == "en"


def test_auto_language_is_checked_every_fourth_decode():
    calls, used = [], []
    eng = NS(cfg={"stream": dict(min_interval_s=1.0, trim_at_s=15.0, max_buffer_s=25.0,
                                 silence_flush_s=1.0, silence_rms=0.008)},
             pick_language=lambda a, fb: calls.append(fb) or "en",
             transcribe_words=lambda a, lang, p: used.append(lang) or [])
    decode = make_transcriber(eng, "auto", None)._decode
    for _ in range(8):
        decode(AUDIO, None)
    assert len(calls) == 2 and used == ["en"] * 8
    used.clear()
    make_transcriber(eng, "id", None)._decode(AUDIO, None)
    assert used == ["id"] and len(calls) == 2  # a fixed language never runs detection


def test_offline_auto_uses_the_same_id_en_rule_as_streaming():
    fixture = str(Path(__file__).parent / "SANITY_ONLY_tts_sample.wav")
    seen = {}
    eng = _engine(probs=[("en", 0.9), ("id", 0.05)])
    eng.model.transcribe = lambda path, **k: (seen.update(k) or iter([NS(text=" hi")]), None)
    assert eng.transcribe_file(fixture) == "hi" and seen["language"] == "en"
    eng.model.detect_language = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not detect"))
    eng.transcribe_file(fixture, "id")
    assert seen["language"] == "id"  # an explicit language is never overridden
