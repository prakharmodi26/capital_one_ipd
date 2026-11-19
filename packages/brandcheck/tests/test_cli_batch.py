import csv
import json

from brandcheck.cli import main
from conftest import FakeModel, ScoreByPhotoModel


def setup(card, tmp_path):
    path = tmp_path / "card.json"
    path.write_text(json.dumps(card))
    return str(path)


def test_score_a_folder(card, photo_folder, tmp_path, capsys):
    out_csv, out_html = tmp_path / "r.csv", tmp_path / "r.html"
    code = main(
        [
            "score",
            str(photo_folder),
            "--card",
            setup(card, tmp_path),
            "--csv",
            str(out_csv),
            "--html",
            str(out_html),
            "--workers",
            "2",
        ],
        model=ScoreByPhotoModel(),
    )
    out, err = capsys.readouterr()
    assert code == 0
    assert "[3/3]" in err
    lines = out.strip().splitlines()
    assert lines[2].startswith("a_good.jpg") or lines[2].startswith("c_other.JPEG")
    assert any(
        line.startswith("b_dark.png") and "40%" in line and "Clear focal point" in line
        for line in lines
    )
    assert len(list(csv.DictReader(out_csv.open(encoding="utf-8")))) == 3
    assert out_html.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_min_score_exit_code(card, photo_folder, tmp_path, capsys):
    card_path = setup(card, tmp_path)
    assert (
        main(
            ["score", str(photo_folder), "--card", card_path, "--min-score", "70", "-q"],
            model=ScoreByPhotoModel(),
        )
        == 3
    )
    assert "1 photo(s) below 70%" in capsys.readouterr().err
    assert (
        main(
            ["score", str(photo_folder / "a_good.jpg"), "--card", card_path, "--min-score", "70"],
            model=ScoreByPhotoModel(),
        )
        == 0
    )


def test_a_failed_photo_means_exit_1(card, photo_folder, tmp_path, capsys):
    (photo_folder / "broken.jpg").write_bytes(b"nope")
    code = main(
        ["score", str(photo_folder), "--card", setup(card, tmp_path), "-q"], model=FakeModel()
    )
    out, err = capsys.readouterr()
    assert code == 1
    assert "1 of 4 photos could not be scored" in err
    assert "broken.jpg" in out and "failed" in out


def test_json_list_for_many_and_errors_included(card, photo_folder, tmp_path, capsys):
    (photo_folder / "broken.jpg").write_bytes(b"nope")
    main(
        ["score", str(photo_folder), "--card", setup(card, tmp_path), "--json", "-q"],
        model=FakeModel(),
    )
    items = json.loads(capsys.readouterr().out)
    assert len(items) == 4
    assert sum("error" in i for i in items) == 1


def test_cache_from_the_command_line(card, photo_folder, tmp_path, capsys):
    args = [
        "score",
        str(photo_folder),
        "--card",
        setup(card, tmp_path),
        "--cache",
        str(tmp_path / "cache"),
    ]
    main(args, model=FakeModel())
    capsys.readouterr()
    second = FakeModel()
    assert main(args, model=second) == 0
    assert second.calls == []
    assert capsys.readouterr().err.count("(cached)") == 3


def test_empty_folder(card, tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["score", str(empty), "--card", setup(card, tmp_path)], model=FakeModel()) == 1
    assert "no .jpg" in capsys.readouterr().err


def test_wrong_key_stops_with_a_clear_message(card, photo_folder, tmp_path, capsys):
    from brandcheck import ModelUnavailable
    from conftest import FlakyModel

    model = FlakyModel([ModelUnavailable("http", 401)] * 10)
    code = main(["score", str(photo_folder), "--card", setup(card, tmp_path), "-q"], model=model)
    assert code == 1
    assert "check VISION_MODEL_API_KEY" in capsys.readouterr().err
