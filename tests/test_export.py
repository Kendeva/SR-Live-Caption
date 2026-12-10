from app import export

WORDS = [{"start": 0.0, "end": 0.4, "text": "Halo"}, {"start": 0.5, "end": 0.9, "text": "semua."},
         {"start": 5.0, "end": 5.5, "text": "Hari"}, {"start": 5.6, "end": 6.0, "text": "ini"}]


def test_groups_on_pause():
    assert [s["text"] for s in export.group_words(WORDS)] == ["Halo semua.", "Hari ini"]


def test_txt_timestamps():
    assert export.to_txt(WORDS, True).splitlines()[1] == "[00:05] Hari ini"
    assert export.to_txt(WORDS).splitlines()[0] == "Halo semua."


def test_srt_format():
    srt = export.to_srt(WORDS)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,000\nHalo semua.")


def test_docx_is_zip():
    assert export.to_docx(WORDS)[:2] == b"PK"


def test_hour_format():
    assert export.fmt_time(3725) == "1:02:05"
