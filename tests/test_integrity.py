"""Academic-integrity guards: no data => scripts refuse (exit 2) and write nothing.

The tiny CSVs below are test inputs only; they are created in a temp dir and never reach the report.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = ("participant_id,ease_of_use,responsiveness,transcription_quality,overall_satisfaction,"
          "usefulness_note_taking,confusing,missing,useful\n")


def run(args: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})


def test_eval_scripts_refuse_without_data(tmp_path):
    env = {"LCK_EVAL_DATA": str(tmp_path), "LCK_EVAL_RESULTS": str(tmp_path / "res")}
    for module in ("run_offline_wer", "run_streaming_eval", "error_analysis"):
        r = run(["-m", f"eval.{module}"], env)
        assert r.returncode == 2, module
        assert "No evaluation data" in r.stderr, module
    assert not (tmp_path / "res").exists()  # nothing generated


def test_analyze_refuses_template_only_csv(tmp_path):
    f = tmp_path / "responses.csv"
    f.write_text(HEADER, encoding="utf-8")
    r = run(["user_testing/analyze_responses.py", str(f)])
    assert r.returncode == 2 and "template" in r.stderr


def test_analyze_rejects_invalid_rating(tmp_path):
    f = tmp_path / "responses.csv"
    f.write_text(HEADER + "T1,4,3,9,4,5,a,b,c\n", encoding="utf-8")
    assert run(["user_testing/analyze_responses.py", str(f)]).returncode == 2


def test_analyze_computes_mean_sd(tmp_path):
    f = tmp_path / "responses.csv"
    f.write_text(HEADER + "T1,4,3,5,4,5,a,b,c\nT2,2,3,3,4,5,,,\n", encoding="utf-8")
    r = run(["user_testing/analyze_responses.py", str(f)])
    assert r.returncode == 0
    assert "ease_of_use" in r.stdout and "mean=3.00" in r.stdout and "sd=1.41" in r.stdout
    assert "only 2 participants" in r.stdout  # warns below the required 5


def test_hardware_info_reports_cpu_and_ram():
    """The report must name the CPU and RAM of the experiment machine; a silent null is a bug."""
    from eval.run_offline_wer import hardware_info
    info = hardware_info()
    assert info["cpu"] and "Family" not in info["cpu"]  # a model name, not the raw architecture string
    assert info["ram_gb"] and info["ram_gb"] > 0
