import json

import pytest

from brandcheck import evaluate, read_labels
from brandcheck.cli import main
from brandcheck.evaluate import format_report
from conftest import ScoreByPhotoModel


def write_labels(folder, text):
    path = folder / "labels.csv"
    path.write_text(text, encoding="utf-8")
    return path


def row(photo, score, answers):
    return {
        "photo": str(photo),
        "ok": True,
        "error": None,
        "result": {
            "brand_score": {"score": score},
            "answers": [
                {
                    "id": i,
                    "name": i,
                    "score": s,
                    "answer": str(s) if s is not None else "not_applicable",
                    "evidence": f"saw {i}",
                }
                for i, s in answers.items()
            ],
        },
    }


def test_read_labels(card, tmp_path):
    path = write_labels(
        tmp_path,
        "photo,on_brand,clear_focal_point,aerial_photo_orientation,notes\n"
        "p/a.jpg,yes,100,na,good\n"
        "p/b.jpg,no,25,,dark\n"
        "p/c.jpg,maybe,60,,\n",
    )
    labels, warnings = read_labels(path, card)
    assert labels[0]["photo"] == str((tmp_path / "p/a.jpg").resolve())
    assert labels[0]["on_brand"] is True
    assert labels[0]["scores"] == {"clear_focal_point": 100, "aerial_photo_orientation": None}
    assert labels[1]["scores"] == {"clear_focal_point": 25}
    assert labels[2]["on_brand"] is None
    assert any("notes" in w for w in warnings)
    assert any("maybe" in w for w in warnings)
    assert any("'60'" in w for w in warnings)


def test_labels_need_a_photo_column(card, tmp_path):
    with pytest.raises(ValueError, match="photo"):
        read_labels(write_labels(tmp_path, "image,on_brand\na.jpg,yes\n"), card)


def test_on_brand_numbers(card, tmp_path):
    labels = [
        {"photo": "a.jpg", "on_brand": True, "scores": {}},
        {"photo": "b.jpg", "on_brand": False, "scores": {}},
        {"photo": "c.jpg", "on_brand": False, "scores": {}},
        {"photo": "d.jpg", "on_brand": True, "scores": {}},
    ]
    scored = [
        row("a.jpg", 90, {}),
        row("b.jpg", 40, {}),
        row("c.jpg", 75, {}),
        row("d.jpg", 60, {}),
    ]
    ob = evaluate(labels, scored, card, threshold=70)["on_brand"]
    assert ob["photos"] == 4
    assert ob["counts"] == {"off_caught": 1, "off_missed": 1, "on_flagged": 1, "on_passed": 1}
    assert ob["accuracy"] == 0.5
    assert ob["off_brand_caught"] == 0.5
    assert {w["photo"] for w in ob["wrong"]} == {"c.jpg", "d.jpg"}
    assert ob["best_accuracy"] >= ob["accuracy"]


def test_best_threshold_finds_a_clean_split(card):
    labels = [{"photo": f"{i}.jpg", "on_brand": i >= 5, "scores": {}} for i in range(10)]
    scored = [row(f"{i}.jpg", 40 + i * 5, {}) for i in range(10)]
    ob = evaluate(labels, scored, card, threshold=90)["on_brand"]
    assert ob["best_accuracy"] == 1.0
    assert ob["best_threshold"] in (65,)


def test_per_rule_agreement(card):
    labels = [
        {"photo": "a.jpg", "on_brand": None, "scores": {"clear_focal_point": 100, "x": 50}},
        {"photo": "b.jpg", "on_brand": None, "scores": {"clear_focal_point": 50}},
        {"photo": "c.jpg", "on_brand": None, "scores": {"clear_focal_point": None}},
    ]
    scored = [
        row("a.jpg", 90, {"clear_focal_point": 100}),
        row("b.jpg", 60, {"clear_focal_point": 0}),
        row("c.jpg", 90, {"clear_focal_point": None}),
    ]
    report = evaluate(labels, scored, card)
    rule = report["criteria"][0]
    assert rule["n"] == 3
    assert rule["exact"] == pytest.approx(2 / 3)
    assert rule["within_one_step"] == pytest.approx(2 / 3)
    assert rule["mean_diff"] == 25
    assert report["disagreements"][0]["photo"] == "b.jpg"
    assert report["disagreements"][0]["gap"] == 50


def test_match_by_file_name_and_missing(card):
    labels = [
        {"photo": "/labels/folder/a.jpg", "on_brand": True, "scores": {}},
        {"photo": "/labels/folder/zzz.jpg", "on_brand": True, "scores": {}},
    ]
    report = evaluate(labels, [row("/other/place/a.jpg", 90, {})], card)
    assert report["compared"] == 1
    assert report["missing"] == ["/labels/folder/zzz.jpg"]
    assert "Compared 1 of 2" in format_report(report)


def test_cli_evaluate_scores_saves_and_reuses(card, photo_folder, tmp_path, capsys):
    (tmp_path / "card.json").write_text(json.dumps(card))
    labels = write_labels(
        photo_folder,
        "photo,on_brand,clear_focal_point\n"
        "a_good.jpg,yes,100\nb_dark.png,no,0\nc_other.JPEG,yes,75\n",
    )
    saved = tmp_path / "scores.json"
    code = main(
        [
            "evaluate",
            str(labels),
            "--card",
            str(tmp_path / "card.json"),
            "--save",
            str(saved),
            "-q",
        ],
        model=ScoreByPhotoModel(),
    )
    first = capsys.readouterr().out
    assert code == 0
    assert "Agreement with labels: 100% of 3 photos" in first
    assert "Clear focal point" in first
    assert "label 0, model 25" in first

    code = main(
        ["evaluate", str(labels), "--card", str(tmp_path / "card.json"), "--results", str(saved)],
        model=ScoreByPhotoModel(),
    )
    assert code == 0
    assert capsys.readouterr().out == first
