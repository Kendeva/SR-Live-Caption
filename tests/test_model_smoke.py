"""Model smoke tests on the clearly-labelled TTS fixtures (software path only, not accuracy data).

Skipped by default because they need the Whisper model (first run downloads it).
Run:  LCK_RUN_MODEL_TESTS=1 python -m pytest tests/test_model_smoke.py     (PowerShell: $env:LCK_RUN_MODEL_TESTS=1)
"""
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("LCK_RUN_MODEL_TESTS") != "1",
                                reason="needs the Whisper model; set LCK_RUN_MODEL_TESTS=1")
HERE = Path(__file__).parent


@pytest.fixture(scope="module")
def engine():
    from app.asr.engine import AsrEngine
    return AsrEngine()


def test_offline_transcript(engine):
    text = engine.transcribe_file(str(HERE / "SANITY_ONLY_tts_sample.wav"), "en").lower()
    assert "machine learning" in text
    assert "machine learning" in engine.transcribe_file(str(HERE / "SANITY_ONLY_tts_sample.wav")).lower()  # auto


def test_auto_language_picks_en_for_english_and_keeps_fallback_on_silence(engine):
    import numpy as np
    from app.asr.streaming import load_audio
    assert engine.pick_language(load_audio(str(HERE / "SANITY_ONLY_tts_sample.wav"))) == "en"
    assert engine.pick_language(np.zeros(16000 * 3, np.float32), "id") == "id"  # no speech


def test_streaming_replay_in_auto_mode(engine):
    from app.asr.streaming import load_audio, replay_audio
    r = replay_audio(load_audio(str(HERE / "SANITY_ONLY_tts_long.wav")), engine, language="auto", speed=4.0)
    assert "gradient descent" in r.text.lower()


def test_streaming_replay_shows_text_before_end(engine):
    from app.asr.streaming import load_audio, replay_audio
    r = replay_audio(load_audio(str(HERE / "SANITY_ONLY_tts_long.wav")), engine, language="en", speed=4.0)
    assert r.first_text_before_end
    assert "gradient descent" in r.text.lower()  # tolerant: Whisper may write "back propagation"
    assert r.max_buffer_s <= engine.cfg["stream"]["max_buffer_s"] + 1
