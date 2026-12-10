"""Aggregate user_testing/responses.csv (real participants only).

Run: python user_testing/analyze_responses.py [responses.csv] [--out summary.csv]
Refuses (exit 2) on a missing, empty, or template-only file, or on invalid ratings.
Prints the per-user table and per-question mean/SD; --out also saves the summary CSV. Free-text comments are grouped per question for
manual theme coding; the script never invents themes or answers.
"""
import csv
import sys
from pathlib import Path
from statistics import mean, stdev

RATINGS = ["ease_of_use", "responsiveness", "transcription_quality", "overall_satisfaction",
           "usefulness_note_taking"]
TEXTS = ["confusing", "missing", "useful"]
HERE = Path(__file__).parent


def die(msg: str) -> None:
    print("ERROR:", msg, file=sys.stderr)
    sys.exit(2)


def main() -> None:
    args = sys.argv[1:]
    out_path = Path(args[args.index("--out") + 1]) if "--out" in args else None
    pos = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--out")]
    path = Path(pos[0]) if pos else HERE / "responses.csv"
    if not path.exists():
        die(f"{path} not found")
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("participant_id") or "").strip()]
    if not rows:
        die("responses.csv has no participant rows (template only). Fill it with REAL participant answers.")
    ids = [r["participant_id"].strip() for r in rows]
    if len(set(ids)) != len(ids):
        die("duplicate participant_id")
    for r in rows:
        for k in RATINGS:
            v = (r.get(k) or "").strip()
            if not v.isdigit() or not 1 <= int(v) <= 5:
                die(f"{r['participant_id']}: {k} must be an integer 1-5, got {v!r}")
    if len(rows) < 5:
        print(f"WARNING: only {len(rows)} participants; the course requires at least 5.\n")

    print("Per participant:")
    print("id".ljust(8) + "".join(k[:14].ljust(16) for k in RATINGS))
    for r in rows:
        print(r["participant_id"].ljust(8) + "".join(r[k].ljust(16) for k in RATINGS))

    summary = []
    print("\nPer question (n, mean, SD):")
    for k in RATINGS:
        xs = [int(r[k]) for r in rows]
        sd = stdev(xs) if len(xs) > 1 else float("nan")
        summary.append({"question": k, "n": len(xs), "mean": round(mean(xs), 2), "sd": round(sd, 2),
                        "min": min(xs), "max": max(xs)})
        print(f"  {k:24s} n={len(xs)} mean={mean(xs):.2f} sd={sd:.2f} min={min(xs)} max={max(xs)}")
    if out_path:
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, list(summary[0]))
            w.writeheader()
            w.writerows(summary)

    print("\nFree-text comments (group them into themes yourself):")
    for k in TEXTS:
        print(f"\n[{k}]")
        for r in rows:
            if (r.get(k) or "").strip():
                print(f"  {r['participant_id']}: {r[k].strip()}")
    if out_path:
        print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
