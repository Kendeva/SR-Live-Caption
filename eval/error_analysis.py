"""Word-level error analysis from the hypotheses written by the eval runners.

Run: python -m eval.error_analysis [--source streaming|offline] [--top 20]

Outputs eval/results/error_summary.csv (S/D/I per condition, technical-term error rate,
EN vs other error rates) and error_examples.csv (reference | system output | error type).

Tags (heuristics, state them in the report):
  technical : token appears in config/glossary.txt (multi-word terms are split into words)
  english   : token is technical OR listed after "# english-only" in config/glossary.txt
              (extend that list with the English words that really occur in your clips)
  possible_hallucination : an insertion run of >= 4 words
"""
import argparse
import jiwer

from app.asr.engine import load_glossary
from eval.normalize import normalize
from eval.run_offline_wer import RESULTS, hyp_path, load_conditions, reference_of, write_csv


def _tokens(lines: list[str]) -> set[str]:
    return {t for line in lines for t in normalize(line).split()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["streaming", "offline"], default="streaming")
    ap.add_argument("--top", type=int, default=20)
    a = ap.parse_args()
    rows = load_conditions()
    terms, extra_english = load_glossary()
    tech = _tokens(terms)
    english = tech | _tokens(extra_english)
    stats: dict[str, dict] = {}
    examples: list[dict] = []
    for r in rows:
        p = hyp_path(a.source, r)
        if not p.exists():
            raise SystemExit(f"ERROR: {p} not found. Run the {a.source} evaluation first.")
        ref, hyp = normalize(reference_of(r)), normalize(p.read_text(encoding="utf-8"))
        out = jiwer.process_words(ref, hyp)
        rw, hw = ref.split(), hyp.split()
        s = stats.setdefault(r["condition"], dict.fromkeys(
            ["S", "D", "I", "N", "tech_total", "tech_err", "en_total", "en_err", "other_total", "other_err"], 0))
        s["S"] += out.substitutions; s["D"] += out.deletions; s["I"] += out.insertions; s["N"] += len(rw)
        for c in out.alignments[0]:
            ref_tok, hyp_tok = rw[c.ref_start_idx:c.ref_end_idx], hw[c.hyp_start_idx:c.hyp_end_idx]
            err = c.type != "equal"
            for t in ref_tok:
                s["tech_total"] += t in tech
                s["tech_err"] += err and t in tech
                grp = "en" if t in english else "other"
                s[f"{grp}_total"] += 1
                s[f"{grp}_err"] += err
            if err:
                tags = []
                if any(t in tech for t in ref_tok + hyp_tok):
                    tags.append("technical")
                if any(t in english for t in ref_tok + hyp_tok):
                    tags.append("english")
                if c.type == "insert" and len(hyp_tok) >= 4:
                    tags.append("possible_hallucination")
                examples.append({"condition": r["condition"], "file": r["file"], "type": c.type,
                                 "reference": " ".join(ref_tok), "system_output": " ".join(hyp_tok),
                                 "tags": "|".join(tags), "ref_pos": c.ref_start_idx})
    rate = lambda e, t: round(e / t, 4) if t else ""  # noqa: E731
    summary = [{"condition": c, "ref_words": s["N"], "substitutions": s["S"], "deletions": s["D"],
                "insertions": s["I"], "technical_term_tokens": s["tech_total"],
                "technical_term_error_rate": rate(s["tech_err"], s["tech_total"]),
                "english_error_rate": rate(s["en_err"], s["en_total"]),
                "other_error_rate": rate(s["other_err"], s["other_total"])} for c, s in sorted(stats.items())]
    write_csv(RESULTS / "error_summary.csv", summary)
    if examples:
        write_csv(RESULTS / "error_examples.csv", examples)
    print("Condition summary:")
    for row in summary:
        print(row)
    print(f"\nTop {a.top} examples (reference | system output | error type):")
    for e in sorted(examples, key=lambda e: ("technical" not in e["tags"], -len(e["reference"] + e["system_output"])))[:a.top]:
        print(f"[{e['condition']}] {e['reference'] or '∅'} | {e['system_output'] or '∅'} | {e['type']} {e['tags']}")
    print(f"\nWrote {RESULTS / 'error_summary.csv'} and error_examples.csv")


if __name__ == "__main__":
    main()
