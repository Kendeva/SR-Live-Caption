from eval.normalize import normalize


def test_normalize():
    assert normalize("Hello,  World!") == "hello world"
    assert normalize("End-to-end don't") == "end to end dont"
    assert normalize("  ") == ""
    assert normalize("Machine Learning (ML)") == "machine learning ml"
    assert normalize("1,000 dan 1.000 dan 3.5") == "1000 dan 1000 dan 35"
    assert normalize("Hello. 2 apples, 3 pears.") == "hello 2 apples 3 pears"


def test_glossary_sections(tmp_path, monkeypatch):
    from app.asr import engine
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "glossary.txt").write_text("# comment\nmachine learning\nAPI\n# english-only: tagging\nserver\n", encoding="utf-8")
    monkeypatch.setattr(engine, "ROOT", tmp_path)
    assert engine.load_glossary() == (["machine learning", "API"], ["server"])
    assert engine.load_glossary_prompt() == "machine learning, API"
