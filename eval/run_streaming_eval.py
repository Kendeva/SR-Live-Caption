"""Streaming evaluation: replay each file through the REAL streaming pipeline at real-time speed.

Records final WER/CER, time-to-first-word, latency of confirmed words and of partial text
(mean/median/p95) and real-time factor (decode time / audio duration). Takes as long as the audio (speed fixed at 1.0).

Run: python -m eval.run_streaming_eval [--conditions eval/data/conditions.csv]
"""
import argparse
from pathlib import Path

import jiwer

from app.asr.engine import AsrEngine, load_config, load_glossary_prompt
from app.asr.streaming import load_audio, replay_audio
from eval.normalize import normalize
from eval.run_offline_wer import (DATA, RESULTS, hyp_path, load_conditions, plot_wer_by_condition,
                                  reference_of, row_opts, write_csv, write_hardware)


def plot_latency(lat_rows: list[dict], path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    conds = sorted({r["condition"] for r in lat_rows})
    data = [[r["latency_s"] for r in lat_rows if r["condition"] == c] for c in conds]
    fig, ax = plt.subplots(figsize=(1.5 * len(conds) + 3, 4))
    ax.boxplot(data, showfliers=False)
    ax.set_xticklabels(conds)
    ax.set_ylabel("Confirm latency per word (s)")
    ax.set_title("Streaming latency distribution (box = IQR, whiskers = 1.5 IQR)")
    plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--conditions", type=Path, default=None)
    a = ap.parse_args()
    rows = load_conditions(a.conditions)
    cfg = load_config()
    glossary = load_glossary_prompt()
    engines: dict = {}
    out, lat_rows = [], []
    for r in rows:
        lang, use_glos, ms = row_opts(r, cfg)
        if ms not in engines:
            engines[ms] = AsrEngine(model_size=ms)
        eng = engines[ms]
        stem = Path(r["file"]).stem
        res = replay_audio(load_audio(str(DATA / r["file"])), eng, language=lang,
                           glossary=glossary if use_glos else None, speed=1.0,
                           csv_path=str(RESULTS / f"streaming_log__{r['condition']}__{stem}.csv"))
        ref_n, hyp_n = normalize(reference_of(r)), normalize(res.text)
        p = hyp_path("streaming", r)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(res.text, encoding="utf-8")
        s = res.stats
        f3 = lambda v: "" if v is None else round(v, 3)  # noqa: E731
        out.append({"file": r["file"], "condition": r["condition"], "language": lang,
                    "use_glossary": int(use_glos), "model": eng.info.model_size, "device": eng.info.device,
                    "audio_s": round(res.audio_s, 1), "ref_words": len(ref_n.split()),
                    "wer": jiwer.wer(ref_n, hyp_n), "cer": jiwer.cer(ref_n, hyp_n),
                    "ttfw_s": f3(res.ttfw_s), "ttfw_confirmed_s": f3(res.ttfw_confirmed_s),
                    "lat_mean_s": f3(s.get("lat_mean_s")), "lat_median_s": f3(s.get("lat_median_s")),
                    "lat_p95_s": f3(s.get("lat_p95_s")),
                    "partial_lat_mean_s": f3(s.get("partial_lat_mean_s")),
                    "partial_lat_median_s": f3(s.get("partial_lat_median_s")),
                    "partial_lat_p95_s": f3(s.get("partial_lat_p95_s")), "rtf": f3(s.get("rtf")),
                    "max_buffer_s": round(res.max_buffer_s, 1)})
        lat_rows += [{"file": r["file"], "condition": r["condition"], "latency_s": x} for x in res.latencies]
        print(f"{r['file']:28s} {r['condition']:22s} WER={out[-1]['wer']:.3f} "
              f"lat_mean={out[-1]['lat_mean_s']} rtf={out[-1]['rtf']}")
    write_csv(RESULTS / "streaming_eval.csv", out)
    if lat_rows:
        write_csv(RESULTS / "streaming_latencies.csv", lat_rows)
        plot_latency(lat_rows, RESULTS / "streaming_latency_by_condition.png")
    write_hardware(next(iter(engines.values())), "hardware_streaming.json")
    plot_wer_by_condition(out, RESULTS / "streaming_wer_by_condition.png", "Streaming WER")
    print(f"Wrote {RESULTS / 'streaming_eval.csv'}")


if __name__ == "__main__":
    main()
