"""Streaming layer on top of a Whisper decoder, plus a real-time file replay tool.

CLI: python -m app.asr.streaming file.wav [--language id|en|auto] [--csv out.csv] [--speed 1.0]
(replays a file in 0.5 s chunks at real-time speed through the SAME code the web app uses;
eval/run_streaming_eval.py uses replay_audio() too)

How it works (plain language):
  * Audio chunks are appended to a rolling buffer.
  * Every ``min_interval_s`` of new audio, Whisper is re-run on the whole buffer
    and gives a *hypothesis*: words with timestamps.
  * LocalAgreement-2: a word becomes *confirmed* only when two consecutive
    hypotheses agree on it. Words that are still changing form the *partial* tail.
  * Once words are confirmed, audio before the last confirmed word is no longer needed,
    so the buffer is trimmed. Trailing silence ends a phrase (everything is confirmed
    and the buffer is dropped); an all-silent buffer is dropped without decoding.
    This keeps the buffer, and therefore decode time, bounded during a 90-minute lecture
    and avoids feeding pure silence/noise to Whisper (hallucination risk).
"""
from __future__ import annotations

import argparse
import bisect
import re
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

import numpy as np

if TYPE_CHECKING:  # imported lazily at runtime: keeps this module light for unit tests
    from app.asr.engine import AsrEngine

SR = 16000
# decode(audio_float32, prompt) -> [(start, end, word)] relative to the start of ``audio``
DecodeFn = Callable[[np.ndarray, "str | None"], "list[tuple[float, float, str]]"]


@dataclass(frozen=True)
class Word:
    """One recognised word; start/end are absolute seconds since the stream started."""
    start: float  # absolute seconds since the stream started
    end: float
    text: str


def _norm(w: str) -> str:
    """Lowercase and drop punctuation so 'Test.' and 'test' count as the same word."""
    return re.sub(r"\W", "", w.lower())


class HypothesisBuffer:
    """LocalAgreement-2 over successive hypotheses (after whisper_streaming)."""

    MARGIN = 0.5

    def __init__(self) -> None:
        self.committed_tail: list[Word] = []  # last few committed words, for overlap removal
        self.prev: list[Word] = []            # previous hypothesis (not yet confirmed)
        self.new: list[Word] = []
        self.last_commit_end = 0.0

    def insert(self, words: list[Word]) -> None:
        # Ignore words before what is already confirmed. Whisper word timestamps jitter by a
        # few 100 ms between decodes, so keep a generous margin; text-based overlap removal
        # below handles re-emitted committed words. (A tight margin dropped real words.)
        """Take the newest hypothesis and drop the words that are already confirmed."""
        self.new = [w for w in words if w.start >= self.last_commit_end - self.MARGIN]
        # Whisper often re-emits the last confirmed words at the buffer start: drop them.
        if self.new and self.committed_tail and abs(self.new[0].start - self.last_commit_end) < 1.0:
            for n in range(min(len(self.committed_tail), len(self.new), 5), 0, -1):
                tail = [_norm(w.text) for w in self.committed_tail[-n:]]
                head = [_norm(w.text) for w in self.new[:n]]
                if tail == head:
                    del self.new[:n]
                    break

    def flush(self) -> list[Word]:
        """Confirm the longest common prefix of previous and new hypothesis."""
        out: list[Word] = []
        while self.new and self.prev and _norm(self.new[0].text) == _norm(self.prev[0].text):
            w = self.new.pop(0)
            self.prev.pop(0)
            out.append(w)
            self.last_commit_end = w.end
        self.prev, self.new = self.new, []
        self._remember(out)
        return out

    def complete(self) -> list[Word]:
        """Confirm everything still pending (end of phrase / end of stream)."""
        out, self.prev = self.prev, []
        if out:
            self.last_commit_end = out[-1].end
        self._remember(out)
        return out

    def _remember(self, out: list[Word]) -> None:
        """Keep the last 10 confirmed words, used to remove words Whisper re-emits."""
        self.committed_tail = (self.committed_tail + out)[-10:]


@dataclass
class Update:
    """One decode step: newly confirmed words, the unstable partial tail, and timing data."""
    confirmed: list[Word]
    partial: list[Word]
    decode_s: float
    buffer_s: float                 # buffer length at decode time
    audio_pos_s: float              # total audio received so far
    wall: float                     # clock() when this update was produced
    latencies: list[float] = field(default_factory=list)  # one per confirmed word
    partial_latency: float | None = None

    @property
    def partial_text(self) -> str:
        """The partial words as one string."""
        return " ".join(w.text for w in self.partial)


class StreamingTranscriber:
    """Rolling-buffer streaming on top of a decode function (algorithm: see module docstring)."""
    def __init__(self, decode: DecodeFn, *, glossary_prompt: str | None = None,
                 min_interval_s: float = 1.0, trim_at_s: float = 15.0,
                 max_buffer_s: float = 25.0, silence_flush_s: float = 1.0,
                 silence_rms: float = 0.008, start_time: float = 0.0,
                 clock: Callable[[], float] = time.perf_counter) -> None:
        self._decode = decode
        self._glossary = glossary_prompt
        self.min_interval_s, self.trim_at_s = min_interval_s, trim_at_s
        self.max_buffer_s, self.silence_flush_s = max_buffer_s, silence_flush_s
        self.silence_rms = silence_rms
        self._clock = clock
        self._lock = threading.Lock()
        self._audio = np.zeros(0, np.float32)
        self._buf_start = int(start_time * SR)    # absolute sample index of _audio[0]
        self._total = self._buf_start             # absolute samples received
        self._last_decode_total = self._total
        self._arr_end: list[int] = []             # end sample of each fed chunk ...
        self._arr_time: list[float] = []          # ... and when it arrived
        self._hyp = HypothesisBuffer()
        self._text_tail = ""                      # confirmed text that left the buffer (prompt)
        self._pending: list[Word] = []            # confirmed words still inside the buffer

    # ---- input -------------------------------------------------------------
    def feed(self, pcm: np.ndarray, arrival: float | None = None) -> None:
        """Append float32 mono 16 kHz samples. ``arrival`` defaults to now."""
        with self._lock:
            self._audio = np.concatenate([self._audio, pcm.astype(np.float32, copy=False)])
            self._total += len(pcm)
            self._arr_end.append(self._total)
            self._arr_time.append(self._clock() if arrival is None else arrival)

    @property
    def buffer_seconds(self) -> float:
        """Length of the audio currently in the buffer."""
        return len(self._audio) / SR

    def ready(self) -> bool:
        """True when enough new audio arrived to run another decode."""
        with self._lock:
            return (self._total - self._last_decode_total) >= self.min_interval_s * SR

    # ---- core --------------------------------------------------------------
    def step(self, final: bool = False) -> Update | None:
        """Decode the current buffer if enough new audio arrived (or ``final``)."""
        with self._lock:
            if not final and (self._total - self._last_decode_total) < self.min_interval_s * SR:
                return None
            audio = self._audio.copy()
            buf_start, total = self._buf_start, self._total
            arr_end, arr_time = list(self._arr_end), list(self._arr_time)
            self._last_decode_total = total
        if audio.size == 0:
            return Update([], list(self._hyp.prev), 0.0, 0.0, total / SR, self._clock()) if final else None

        buf_start_s = buf_start / SR
        decode_s = 0.0
        tail_n = int(self.silence_flush_s * SR)
        all_silent = self._rms(audio) < self.silence_rms
        tail_silent = audio.size >= tail_n and self._rms(audio[-tail_n:]) < self.silence_rms
        drop_all = False

        if all_silent:
            # Nothing but silence: skip the (hallucination-prone) decode entirely.
            confirmed = self._hyp.complete()
            drop_all = True
        else:
            t0 = self._clock()
            hyp = [Word(s + buf_start_s, e + buf_start_s, t)
                   for s, e, t in self._decode(audio, self._prompt())]
            decode_s = self._clock() - t0
            self._hyp.insert(hyp)
            confirmed = self._hyp.flush()
            if final or tail_silent:
                confirmed += self._hyp.complete()  # phrase ended: nothing more will change
                drop_all = True

        buf_len_s = audio.size / SR
        trim_to: int | None = None
        if drop_all:
            trim_to = total
        elif buf_len_s > self.max_buffer_s:
            confirmed += self._hyp.complete()      # hard cap: force-confirm and restart
            trim_to = total
        elif buf_len_s > self.trim_at_s and self._hyp.last_commit_end > buf_start_s:
            trim_to = int(self._hyp.last_commit_end * SR)

        now = self._clock()
        lats = [now - self._arrival_of(w.end, arr_end, arr_time) for w in confirmed]
        partial = list(self._hyp.prev)
        p_lat = now - self._arrival_of(partial[-1].end, arr_end, arr_time) if partial else None
        self._pending += confirmed
        if trim_to is not None:
            self._drop_until(trim_to)
        return Update(confirmed, partial, decode_s, buf_len_s, total / SR, now, lats, p_lat)

    # ---- helpers -----------------------------------------------------------
    def _prompt(self) -> str | None:
        """Decoder prompt: glossary plus the confirmed text that already left the buffer."""
        parts = [p for p in (self._glossary, self._text_tail.strip()) if p]
        return ". ".join(parts)[-400:] or None

    @staticmethod
    def _rms(a: np.ndarray) -> float:
        """Root-mean-square level of float audio (0 for empty input)."""
        return float(np.sqrt(np.mean(np.square(a)))) if a.size else 0.0

    @staticmethod
    def _arrival_of(end_s: float, arr_end: list[int], arr_time: list[float]) -> float:
        """Wall time when the chunk containing audio second ``end_s`` arrived."""
        if not arr_end:
            return 0.0
        i = min(bisect.bisect_left(arr_end, int(end_s * SR)), len(arr_end) - 1)
        return arr_time[i]

    def _drop_until(self, abs_sample: int) -> None:
        # Only text that has LEFT the buffer may go into the decoder prompt. Prompting with
        # words still inside the buffer makes Whisper treat them as repetition and drop them.
        """Trim the buffer up to ``abs_sample`` and move the words that left it into the prompt text."""
        gone = [w for w in self._pending if w.end <= abs_sample / SR + 0.05]
        if gone:
            self._pending = self._pending[len(gone):]
            self._text_tail = (self._text_tail + " " + " ".join(w.text for w in gone))[-200:]
        with self._lock:
            n = max(0, min(abs_sample - self._buf_start, len(self._audio)))
            self._audio = self._audio[n:]
            self._buf_start += n
            k = bisect.bisect_right(self._arr_end, self._buf_start)
            del self._arr_end[:k], self._arr_time[:k]


# ---- real-time replay (CLI + evaluation) -------------------------------------
@dataclass
class ReplayResult:
    """Everything measured while replaying one file: words, latencies, TTFW, buffer size, stats."""
    words: list[Word]
    updates: list[Update]
    latencies: list[float]
    audio_s: float
    wall_s: float
    decode_total_s: float
    ttfw_s: float | None            # first text (partial or confirmed) shown - first word start
    ttfw_confirmed_s: float | None
    max_buffer_s: float
    first_text_before_end: bool
    stats: dict[str, float] = field(default_factory=dict)
    partial_latencies: list[float] = field(default_factory=list)  # per update that showed partial text

    @property
    def text(self) -> str:
        """The confirmed words as one transcript string."""
        return " ".join(w.text for w in self.words)


def load_audio(path: str) -> np.ndarray:
    """Decode any audio file to float32 mono 16 kHz."""
    from faster_whisper.audio import decode_audio
    return decode_audio(path, sampling_rate=SR)


def make_transcriber(engine: "AsrEngine", language: str, glossary: str | None,
                     clock=time.perf_counter, start_time: float = 0.0) -> StreamingTranscriber:
    """Build a StreamingTranscriber wired to ``engine`` with the parameters from config/default.yaml."""
    s = engine.cfg["stream"]
    lang = {"cur": None if language == "auto" else language, "n": 0}

    def decode(audio: np.ndarray, prompt: str | None):
        if language == "auto":  # ID/EN only, re-checked every 4th decode (one extra encoder pass)
            if lang["n"] % 4 == 0:
                lang["cur"] = engine.pick_language(audio, lang["cur"])
            lang["n"] += 1
        return engine.transcribe_words(audio, lang["cur"], prompt)

    return StreamingTranscriber(
        decode, glossary_prompt=glossary,
        min_interval_s=s["min_interval_s"], trim_at_s=s["trim_at_s"],
        max_buffer_s=s["max_buffer_s"], silence_flush_s=s["silence_flush_s"],
        silence_rms=s["silence_rms"], start_time=start_time, clock=clock)


def replay_audio(audio: np.ndarray, engine: "AsrEngine", *, language: str = "auto",
                 glossary: str | None = None, speed: float = 1.0,
                 csv_path: str | None = None, verbose: bool = False) -> ReplayResult:
    """Feed ``audio`` in chunks as if it arrived live; decode while later chunks 'arrive'."""
    from app.asr.metrics import MetricsLogger, percentile, summarize

    chunk = int(engine.cfg["stream"]["chunk_s"] * SR)
    tr = make_transcriber(engine, language, glossary)
    t0 = time.perf_counter()
    log = MetricsLogger(csv_path, t0) if csv_path else None
    words: list[Word] = []
    updates: list[Update] = []
    i, n = 0, len(audio)

    def handle(u: Update | None) -> None:
        if u is None:
            return
        updates.append(u)
        words.extend(u.confirmed)
        if log:
            log.log(u)
        if verbose and (u.confirmed or u.partial):
            print(f"[{u.wall - t0:6.2f}s] OK: {' '.join(w.text for w in u.confirmed)}"
                  f" | ...{u.partial_text}   (buf {u.buffer_s:.1f}s, decode {u.decode_s:.2f}s)")

    while i < n:
        elapsed_audio = (time.perf_counter() - t0) * speed
        fed = False
        while i < n and min(i + chunk, n) / SR <= elapsed_audio + 1e-9:
            end = min(i + chunk, n)
            tr.feed(audio[i:end], arrival=t0 + end / SR / speed)
            i, fed = end, True
        u = tr.step()
        handle(u)
        if not fed and u is None:
            time.sleep(0.01)
    handle(tr.step(final=True))
    wall = time.perf_counter() - t0
    if log:
        log.close()

    lats = [x for u in updates for x in u.latencies]
    shown = [u for u in updates if u.confirmed or u.partial]
    conf = [u for u in updates if u.confirmed]
    ttfw = ttfw_c = None
    if shown:
        first = (shown[0].confirmed + shown[0].partial)[0]
        ttfw = (shown[0].wall - t0) * speed - first.start
    if conf:
        ttfw_c = (conf[0].wall - t0) * speed - conf[0].confirmed[0].start
    res = ReplayResult(
        words, updates, lats, n / SR, wall, sum(u.decode_s for u in updates), ttfw, ttfw_c,
        max((u.buffer_s for u in updates), default=0.0),
        bool(shown) and (shown[0].wall - t0) * speed < n / SR)
    res.partial_latencies = [u.partial_latency for u in updates if u.partial_latency is not None]
    if lats:
        res.stats = summarize(lats, res.decode_total_s, res.audio_s)
    if res.partial_latencies:
        res.stats.update({"partial_lat_mean_s": sum(res.partial_latencies) / len(res.partial_latencies),
                          "partial_lat_median_s": percentile(res.partial_latencies, 50),
                          "partial_lat_p95_s": percentile(res.partial_latencies, 95)})
    return res


def main() -> None:
    """CLI: replay a WAV through the streaming pipeline and print text, latency and RTF."""
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--language", default=None)
    ap.add_argument("--csv", default=None)
    ap.add_argument("--speed", type=float, default=1.0)
    a = ap.parse_args()
    from app.asr.engine import AsrEngine, load_config, load_glossary_prompt

    cfg = load_config()
    eng = AsrEngine()
    print(eng.info)
    glossary = load_glossary_prompt() if cfg.get("use_glossary_prompt") else None
    r = replay_audio(load_audio(a.wav), eng, language=a.language or cfg["language"],
                     glossary=glossary, speed=a.speed, csv_path=a.csv, verbose=True)
    print("\nFINAL:", r.text)
    print(f"audio={r.audio_s:.1f}s wall={r.wall_s:.1f}s max_buffer={r.max_buffer_s:.1f}s "
          f"text_before_end={r.first_text_before_end} ttfw={r.ttfw_s}")
    print("stats:", {k: round(v, 3) for k, v in r.stats.items()})


if __name__ == "__main__":
    main()
