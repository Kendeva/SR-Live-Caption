"""Transcript export: .txt, .docx, .srt. Input is a list of {start, end, text} word dicts."""
from __future__ import annotations

import io
from typing import Iterable


def group_words(words: Iterable[dict], max_gap: float = 1.2, max_words: int = 25) -> list[dict]:
    """Group words into lines: break on a pause, on sentence end (after >= 6 words), or length."""
    segs: list[dict] = []
    cur: list[dict] = []
    for w in words:
        if cur:
            ends_sentence = cur[-1]["text"].rstrip().endswith((".", "?", "!")) and len(cur) >= 6
            if w["start"] - cur[-1]["end"] > max_gap or len(cur) >= max_words or ends_sentence:
                segs.append(_seg(cur))
                cur = []
        cur.append(w)
    if cur:
        segs.append(_seg(cur))
    return segs


def _seg(ws: list[dict]) -> dict:
    """Merge consecutive words into one {start, end, text} line."""
    return {"start": ws[0]["start"], "end": ws[-1]["end"], "text": " ".join(w["text"] for w in ws)}


def fmt_time(sec: float) -> str:
    """Seconds -> mm:ss (or h:mm:ss for one hour and longer)."""
    s = int(sec)
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def to_txt(words: list[dict], timestamps: bool = False) -> str:
    """Plain-text transcript, one line per group, optionally prefixed with [mm:ss]."""
    segs = group_words(words)
    return "\n".join((f"[{fmt_time(s['start'])}] " if timestamps else "") + s["text"] for s in segs) + "\n"


def to_docx(words: list[dict], timestamps: bool = False, title: str = "Transkrip Kuliah") -> bytes:
    """Word document (python-docx) with one paragraph per group; returns the file bytes."""
    from docx import Document
    doc = Document()
    doc.add_heading(title, level=1)
    for s in group_words(words):
        p = doc.add_paragraph()
        if timestamps:
            p.add_run(f"[{fmt_time(s['start'])}] ").bold = True
        p.add_run(s["text"])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _srt_time(t: float) -> str:
    """Seconds -> SRT timestamp HH:MM:SS,mmm."""
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"


def to_srt(words: list[dict]) -> str:
    """SubRip subtitles; each cue lasts at least 1 s."""
    out = []
    for i, s in enumerate(group_words(words, max_words=12), 1):
        end = max(s["end"], s["start"] + 1.0)
        out.append(f"{i}\n{_srt_time(s['start'])} --> {_srt_time(end)}\n{s['text']}\n")
    return "\n".join(out)
