import csv
import json

from alignlyphotos import ModelUnavailable
from alignlyphotos.cli import main
from conftest import FakeModel, FlakyModel, ScoreByPhotoModel


def test_check_one_photo_prints_every_rule(full_card_file, photo_bytes, tmp_path, capsys):
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    code = main(
        ["check", str(tmp_path / "p.jpg"), "--card", str(full_card_file)],
        model=FakeModel(levels={"bright_natural_light": "misses"}),
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "  Misses (1)\n    Bright, natural light\n      Seen for bright_natural_light." in out
    assert out.index("Misses (1)") < out.index("Meets (")  # grouped like the app: misses first
    assert "Seen for bright_natural_light." in out
    assert "4 calls in" in out and "400 prompt + 80 output tokens" in out
    assert "Card 'Test brand'" in out


def test_calls_option(full_card_file, photo_bytes, tmp_path):
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    model = FakeModel()
    args = ["check", str(tmp_path / "p.jpg"), "--card", str(full_card_file), "--calls"]
    assert main([*args, "one"], model=model) == 0
    assert len(model.rule_calls()) == 1
    model = FakeModel()
    main([*args, "Bright, natural light|No illustration on the photo"], model=model)
    assert sorted(len(c["schema"]["properties"]) for c in model.rule_calls()) == [1, 2]


def test_check_json_output(full_card_file, photo_bytes, tmp_path, capsys):
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    main(
        ["check", str(tmp_path / "p.jpg"), "--card", str(full_card_file), "--json"],
        model=FakeModel(),
    )
    data = json.loads(capsys.readouterr().out)
    assert data["rules"][0] == {
        "name": "Bright, natural light",
        "level": "meets",
        "justification": "Seen for bright_natural_light.",
        "applies_to": None,
        "decided_by": "model",
    }


def test_check_a_folder(full_card_file, photo_folder, tmp_path, capsys):
    out_csv, out_html = tmp_path / "r.csv", tmp_path / "r.html"
    code = main(
        [
            "check",
            str(photo_folder),
            "--card",
            str(full_card_file),
            "--csv",
            str(out_csv),
            "--html",
            str(out_html),
            "--workers",
            "2",
            "--max-calls",
            "3",
        ],
        model=ScoreByPhotoModel(),
    )
    out, err = capsys.readouterr()
    assert code == 0 and "[3/3]" in err
    assert any(
        line.startswith("b_dark.png") and line.endswith("Bright, natural light")
        for line in out.splitlines()
    )
    assert len(list(csv.DictReader(out_csv.open(encoding="utf-8")))) == 3
    assert out_html.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_a_failed_photo_means_exit_1(full_card_file, photo_folder, capsys):
    (photo_folder / "broken.jpg").write_bytes(b"nope")
    code = main(
        ["check", str(photo_folder), "--card", str(full_card_file), "-q"], model=FakeModel()
    )
    out, err = capsys.readouterr()
    assert code == 1
    assert "1 of 4 photos could not be checked" in err
    assert "broken.jpg" in out and "failed" in out


def test_cache_from_the_command_line(full_card_file, photo_folder, tmp_path, capsys):
    args = [
        "check",
        str(photo_folder),
        "--card",
        str(full_card_file),
        "--cache",
        str(tmp_path / "cache"),
    ]
    main(args, model=FakeModel())
    capsys.readouterr()
    second = FakeModel()
    assert main(args, model=second) == 0
    assert second.calls == []
    assert capsys.readouterr().err.count("(cached)") == 3


def test_empty_folder(full_card_file, tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["check", str(empty), "--card", str(full_card_file)], model=FakeModel()) == 1
    assert "no .jpg" in capsys.readouterr().err


def test_bad_card_file_gives_a_clear_error(tmp_path, photo_bytes, capsys):
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    (tmp_path / "card.py").write_text("card = 1\n")
    assert (
        main(
            ["check", str(tmp_path / "p.jpg"), "--card", str(tmp_path / "card.py")],
            model=FakeModel(),
        )
        == 1
    )
    assert "card is not valid" in capsys.readouterr().err


def test_missing_model_settings_give_a_clear_error(
    full_card_file, photo_bytes, tmp_path, capsys, monkeypatch
):
    for var in ("VISION_MODEL_BASE_URL", "VISION_MODEL_API_KEY", "VISION_MODEL_NAME"):
        monkeypatch.delenv(var, raising=False)
    (tmp_path / "p.jpg").write_bytes(photo_bytes)
    assert main(["check", str(tmp_path / "p.jpg"), "--card", str(full_card_file)]) == 1
    assert "VISION_MODEL_BASE_URL" in capsys.readouterr().err


def test_wrong_key_stops_with_a_clear_message(full_card_file, photo_folder, capsys):
    model = FlakyModel([ModelUnavailable("http", 401)] * 20)
    code = main(["check", str(photo_folder), "--card", str(full_card_file), "-q"], model=model)
    assert code == 1
    assert "check VISION_MODEL_API_KEY" in capsys.readouterr().err
