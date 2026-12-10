"""Per-update latency / real-time-factor logging and summaries."""
from __future__ import annotations

import csv
from pathlib import Path
from statistics import mean, median
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.asr.streaming import Update

FIELDS = ["wall_s", "audio_pos_s", "buffer_s", "decode_s", "n_confirmed", "latency_mean_s",
          "partial_latency_s", "partial_text"]


class MetricsLogger:
    """Writes one CSV row per streaming update. ``t0`` is the stream's wall-clock start."""

    def __init__(self, path: str | Path, t0: float) -> None:
        self.t0 = t0
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._f = open(path, "w", newline="", encoding="utf-8")
        self._w = csv.DictWriter(self._f, FIELDS)
        self._w.writeheader()

    def log(self, u: Update) -> None:
        """Write one CSV row for this update."""
        self._w.writerow({
            "wall_s": f"{u.wall - self.t0:.3f}", "audio_pos_s": f"{u.audio_pos_s:.3f}",
            "buffer_s": f"{u.buffer_s:.3f}", "decode_s": f"{u.decode_s:.3f}",
            "n_confirmed": len(u.confirmed),
            "latency_mean_s": f"{mean(u.latencies):.3f}" if u.latencies else "",
            "partial_latency_s": f"{u.partial_latency:.3f}" if u.partial_latency is not None else "",
            "partial_text": u.partial_text,
        })

    def close(self) -> None:
        """Close the CSV file."""
        self._f.close()


def percentile(xs: list[float], p: float) -> float:
    """Linear-interpolated percentile, p in 0..100."""
    s = sorted(xs)
    k = (len(s) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summarize(latencies: list[float], decode_total_s: float, audio_s: float) -> dict[str, float]:
    """Latency stats of confirmed words (seconds) and real-time factor = decode time / audio time."""
    if not latencies:
        raise ValueError("no confirmed words: cannot summarize latency")
    return {"lat_mean_s": mean(latencies), "lat_median_s": median(latencies),
            "lat_p95_s": percentile(latencies, 95), "rtf": decode_total_s / audio_s}
