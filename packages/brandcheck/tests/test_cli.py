import json

from brandcheck.cli import main
from conftest import FakeModel


def test_make_card_saves_the_card(card, tmp_path, capsys):
    guideline = tmp_path / "guideline.md"
    guideline.write_text("# Lighting\n\nPhotos must be bright.\n")
    out = tmp_path / "card.json"
    reply = {k: card[k] for k in ("fields", "mood_axes", "not_compiled")}
    code = main(
        ["make-card", str(guideline), "-o", str(out)], model=FakeModel(card_replies=[reply])
    )
    assert code == 0
    assert json.loads(out.read_text())["fields"]
    assert "saved to" in capsys.readouterr().out


def test_score_prints_the_brand_match(card, photo_bytes, tmp_path, capsys):
    (tmp_path / "card.json").write_text(json.dumps(card))
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    code = main(
        ["score", str(tmp_path / "p.jpg"), "--card", str(tmp_path / "card.json")],
        model=FakeModel(scores={"clear_focal_point": "75"}),
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "Brand match: 80%" in out
    assert "Must-pass missed: Clear focal point (75)" in out


def test_score_json_output(card, photo_bytes, tmp_path, capsys):
    (tmp_path / "card.json").write_text(json.dumps(card))
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    main(
        ["score", str(tmp_path / "p.jpg"), "--card", str(tmp_path / "card.json"), "--json"],
        model=FakeModel(),
    )
    assert json.loads(capsys.readouterr().out)["brand_score"]["score"] == 100


def test_missing_model_settings_give_a_clear_error(
    card, photo_bytes, tmp_path, capsys, monkeypatch
):
    for name in ("VISION_MODEL_BASE_URL", "VISION_MODEL_API_KEY", "VISION_MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "card.json").write_text(json.dumps(card))
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    code = main(["score", str(tmp_path / "p.jpg"), "--card", str(tmp_path / "card.json")])
    assert code == 1
    assert "VISION_MODEL_BASE_URL" in capsys.readouterr().err


def test_missing_file_gives_an_error_not_a_crash(tmp_path, capsys):
    code = main(["make-card", str(tmp_path / "nope.md")], model=FakeModel())
    assert code == 1
    assert "error" in capsys.readouterr().err
