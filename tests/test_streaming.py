"""Unit tests for streaming logic. Synthetic audio/decoders here are test fixtures ONLY."""
import numpy as np

from app.asr.streaming import SR, HypothesisBuffer, StreamingTranscriber, Word


def W(s, e, t):
    return Word(s, e, t)


def test_local_agreement_confirms_only_agreed_prefix():
    h = HypothesisBuffer()
    h.insert([W(0, .5, "hello"), W(.5, 1, "wurld")])
    assert h.flush() == []                       # first hypothesis: nothing agreed yet
    h.insert([W(0, .5, "Hello,"), W(.5, 1, "world"), W(1, 1.5, "again")])
    assert [w.text for w in h.flush()] == ["Hello,"]   # punctuation/case ignored; 'world' changed
    assert [w.text for w in h.prev] == ["world", "again"]
    h.insert([W(.5, 1, "world"), W(1, 1.5, "again")])
    assert [w.text for w in h.flush()] == ["world", "again"]


def test_overlap_with_committed_is_dropped():
    h = HypothesisBuffer()
    h.insert([W(0, .5, "a"), W(.5, 1, "b")]); h.flush()
    h.insert([W(0, .5, "a"), W(.5, 1, "b"), W(1, 1.5, "c")]); h.flush()
    # whisper re-emits committed words 'b' at start of the next window
    h.insert([W(.6, 1, "b"), W(1, 1.5, "c"), W(1.5, 2, "d")])
    assert [w.text for w in h.new] == ["c", "d"]


def _fake_decode(audio, prompt):
    """One word per 0.5 s window that is loud. Deterministic stand-in for Whisper."""
    out, step = [], SR // 2
    for k in range(0, len(audio) - step + 1, step):
        if np.sqrt(np.mean(audio[k:k + step] ** 2)) > 0.05:
            out.append((k / SR, (k + step) / SR, f"w{k}"))
    return out


def _speech(n):
    t = np.arange(n) / SR
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def test_partial_before_end_and_confirmed_words_monotonic():
    clock = [0.0]
    tr = StreamingTranscriber(_fake_decode, clock=lambda: clock[0], min_interval_s=1.0)
    seen_partial = False
    confirmed = []
    for i in range(10):                      # 5 s of continuous 'speech'
        clock[0] += 0.5
        tr.feed(_speech(SR // 2))
        u = tr.step()
        if u:
            seen_partial |= bool(u.partial)
            confirmed += u.confirmed
    assert seen_partial and confirmed
    assert [w.start for w in confirmed] == sorted(w.start for w in confirmed)


def test_30_minute_stream_keeps_buffer_bounded():
    """6 s speech + 24 s silence, repeated for 30 min, fed in 0.5 s chunks."""
    clock = [0.0]
    tr = StreamingTranscriber(_fake_decode, clock=lambda: clock[0], max_buffer_s=25, trim_at_s=15)
    max_buf, confirmed = 0.0, []
    for i in range(30 * 60 * 2):
        clock[0] += 0.5
        speaking = (i // 12) % 60 < 1 or ((i * 0.5) % 30) < 6
        tr.feed(_speech(SR // 2) if speaking else np.zeros(SR // 2, np.float32))
        u = tr.step()
        max_buf = max(max_buf, tr.buffer_seconds)
        if u:
            confirmed += u.confirmed
    u = tr.step(final=True)
    if u:
        confirmed += u.confirmed
    assert max_buf <= 25.5
    assert len(confirmed) > 100
    assert [w.start for w in confirmed] == sorted(w.start for w in confirmed)
    assert tr.buffer_seconds == 0.0


def test_continuous_speech_is_trimmed():
    """Non-stop speech for 60 s must not grow the buffer past max_buffer_s."""
    clock = [0.0]
    tr = StreamingTranscriber(_fake_decode, clock=lambda: clock[0], max_buffer_s=25, trim_at_s=15)
    mx = 0.0
    for _ in range(120):
        clock[0] += 0.5
        tr.feed(_speech(SR // 2)); tr.step()
        mx = max(mx, tr.buffer_seconds)
    assert mx <= 25.5


def test_latency_uses_arrival_time():
    clock = [0.0]
    tr = StreamingTranscriber(_fake_decode, clock=lambda: clock[0])
    lat = []
    for _ in range(8):
        clock[0] += 0.5
        tr.feed(_speech(SR // 2))
        u = tr.step()
        if u:
            lat += u.latencies
    assert lat and all(x >= 0 for x in lat)
