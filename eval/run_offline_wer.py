"""Offline (whole-file) WER/CER per file and condition, plus the helpers shared by the other
eval scripts (conditions loading, hardware info, CSV/plot output).

Run: python -m eval.run_offline_wer [--conditions eval/data/conditions.csv]
Exits non-zero with an explanation if there is no real data: no fake data is ever generated.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

import jiwer

from app.asr.engine import ROOT, AsrEngine, load_config, load_glossary_prompt
from eval.normalize import normalize

# Env overrides exist only so smoke tests can run in a scratch dir and never touch eval/results.
DATA = Path(os.environ.get("LCK_EVAL_DATA", ROOT / "eval" / "data"))
RESULTS = Path(os.environ.get("LCK_EVAL_RESULTS", ROOT / "eval" / "results"))
TEMPLATE = "file,condition,language,use_glossary,model_size\nclip01.wav,baseline_clean_mic,auto,1,\n"


def die(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def load_conditions(path: Path | None = None) -> list[dict]:
    """Rows of eval/data/conditions.csv. Each audio file needs a same-name .txt reference."""
    path = path or DATA / "conditions.csv"
    if not path.exists():
        die(f"{path} not found. No evaluation data. Record real audio, write the reference "
            f"transcripts BY HAND, then create conditions.csv (see eval/README.md). Example:\n{TEMPLATE}")
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("file") or "").strip()]
    if not rows:
        die(f"{path} has no rows. Nothing to evaluate; no fake data will be generated.")
    missing = []
    for r in rows:
        if not (r.get("condition") or "").strip():
            die(f"row for {r['file']} has no condition label")
        audio = DATA / r["file"]
        ref = audio.with_suffix(".txt")
        if not audio.exists():
            missing.append(str(audio))
        if not ref.exists() or not ref.read_text(encoding="utf-8").strip():
            missing.append(f"{ref} (missing or empty reference)")
    if missing:
        die("missing files:\n  " + "\n  ".join(missing))
    return rows


def reference_of(row: dict) -> str:
    return (DATA / row["file"]).with_suffix(".txt").read_text(encoding="utf-8")


def hyp_path(mode: str, row: dict) -> Path:
    return RESULTS / f"hyp_{mode}__{row['condition']}__{Path(row['file']).stem}.txt"


def row_opts(row: dict, cfg: dict) -> tuple[str, bool, str | None]:
    lang = (row.get("language") or "").strip() or cfg["language"]
    glos = (row.get("use_glossary") or "1").strip() not in ("0", "false", "no")
    return lang, glos, (row.get("model_size") or "").strip() or None


def _cpu_and_ram() -> tuple[str, float | None]:
    """CPU model name and RAM (GB). Standard library only: `wmic` no longer exists on current Windows."""
    cpu, ram = platform.processor(), None
    try:
        if sys.platform == "win32":
            import ctypes
            import winreg

            class MemStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total_phys", ctypes.c_ulonglong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("avail_phys", "total_page", "avail_page", "total_virt",
                                                              "avail_virt", "avail_ext")]
            m = MemStatus(length=ctypes.sizeof(MemStatus))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            ram = m.total_phys
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                cpu = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        elif sys.platform == "darwin":
            sysctl = lambda key: subprocess.run(["sysctl", "-n", key], capture_output=True, text=True,  # noqa: E731
                                                timeout=10).stdout.strip()
            ram, cpu = int(sysctl("hw.memsize")), sysctl("machdep.cpu.brand_string") or cpu
        else:
            ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
    except Exception:  # leave what we have; the caller prints null, never a made-up value
        pass
    return cpu, round(ram / 2**30, 1) if ram else None


def hardware_info(engine=None) -> dict:
    """Machine description to paste into the report (document hardware for every experiment)."""
    cpu, ram_gb = _cpu_and_ram()
    info = {"platform": platform.platform(), "cpu": cpu, "python": platform.python_version()}
    try:
        info["gpu"] = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        info["gpu"] = None
    info["ram_gb"] = ram_gb
    if engine is not None:
        info.update(model=engine.info.model_size, device=engine.info.device,
                    compute_type=engine.info.compute_type)
    return info


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def write_hardware(engine, name: str) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / name).write_text(json.dumps(hardware_info(engine), indent=2), encoding="utf-8")


def plot_wer_by_condition(rows: list[dict], path: Path, title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    conds = sorted({r["condition"] for r in rows})
    vals = [[r["wer"] for r in rows if r["condition"] == c] for c in conds]
    means = [sum(v) / len(v) for v in vals]
    fig, ax = plt.subplots(figsize=(1.5 * len(conds) + 3, 4))
    ax.bar(conds, [m * 100 for m in means], color="#1a56db")
    for i, v in enumerate(vals):
        ax.scatter([i] * len(v), [x * 100 for x in v], color="black", s=12, zorder=3)
    ax.set_ylabel("WER (%)")
    ax.set_title(title + " (bar = mean, dots = files)")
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
    out = []
    for r in rows:
        lang, use_glos, ms = row_opts(r, cfg)
        if ms not in engines:
            engines[ms] = AsrEngine(model_size=ms)
        eng = engines[ms]
        t0 = time.perf_counter()
        hyp = eng.transcribe_file(str(DATA / r["file"]), lang, glossary if use_glos else None)
        dt = time.perf_counter() - t0
        ref_n, hyp_n = normalize(reference_of(r)), normalize(hyp)
        p = hyp_path("offline", r)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(hyp, encoding="utf-8")
        out.append({"file": r["file"], "condition": r["condition"], "language": lang,
                    "use_glossary": int(use_glos), "model": eng.info.model_size, "device": eng.info.device,
                    "ref_words": len(ref_n.split()), "wer": jiwer.wer(ref_n, hyp_n),
                    "cer": jiwer.cer(ref_n, hyp_n), "decode_s": round(dt, 2)})
        print(f"{r['file']:30s} {r['condition']:24s} WER={out[-1]['wer']:.3f} CER={out[-1]['cer']:.3f}")
    write_csv(RESULTS / "offline_wer.csv", out)
    write_hardware(next(iter(engines.values())), "hardware_offline.json")
    plot_wer_by_condition(out, RESULTS / "offline_wer_by_condition.png", "Offline WER")
    print(f"Wrote {RESULTS / 'offline_wer.csv'}")


if __name__ == "__main__":
    main()
