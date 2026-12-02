import json

import pytest

from alignlyphotos import check_many, evaluate, find_photos, read_labels
from alignlyphotos.cli import main
from alignlyphotos.evaluate import format_report
from conftest import FakeModel, ScoreByPhotoModel

LIGHT, ILLUSTRATION = "Bright, natural light", "No illustration on the photo"


def write_labels(folder, text):
    path = folder / "labels.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_read_labels(card, tmp_path):
    path = write_labels(
        tmp_path,
        f'photo,"{LIGHT}",{ILLUSTRATION},notes\n'
        "p/a.jpg,Meets,na,good\n"
        "p/b.jpg,misses,,dark\n"
        "p/c.jpg,75,,\n",
    )
    labels, warnings = read_labels(path, card)
    assert labels[0] == {
        "photo": str((tmp_path / "p/a.jpg").resolve()),
        "levels": {LIGHT: "meets", ILLUSTRATION: "not_applicable"},
    }
    assert labels[1]["levels"] == {LIGHT: "misses"}
    assert labels[2]["levels"] == {}
    assert any("notes" in w for w in warnings)
    assert any("'75'" in w for w in warnings)


def test_labels_need_a_photo_column(card, tmp_path):
    with pytest.raises(ValueError, match="photo"):
        read_labels(write_labels(tmp_path, "image\na.jpg\n"), card)


def test_evaluate_compares_levels(card, photo_folder):
    labels, _ = read_labels(
        write_labels(
            photo_folder,
            f'photo,"{LIGHT}",{ILLUSTRATION}\n'
            "a_good.jpg,meets,misses\n"
            "b_dark.png,misses,meets\n"
            "c_other.JPEG,mixed,\n"
            "missing.jpg,meets,\n",
        ),
        card,
    )
    rows = check_many(find_photos([photo_folder]), card, ScoreByPhotoModel())
    report = evaluate(labels, rows, card)
    assert (report["compared_photos"], report["compared_answers"]) == (3, 5)
    assert report["missing"] == [str((photo_folder / "missing.jpg").resolve())]
    assert report["agree"] == 3 / 5
    assert report["confusion"]["misses"] == {"misses": 1, "meets": 1}
    light = next(r for r in report["rules"] if r["rule"] == LIGHT)
    assert (light["n"], light["misses_labelled"], light["misses_caught"]) == (3, 1, 1)
    assert [(d["rule"], d["label"], d["model"]) for d in report["disagreements"]] == [
        (ILLUSTRATION, "misses", "meets"),
        (LIGHT, "mixed", "meets"),
    ]
    text = format_report(report)
    assert "Same level as the label: 60%" in text
    assert "a_good.jpg  No illustration on the photo: label misses, alignlyphotos meets" in text


def test_nothing_to_compare(card, photo_folder):
    labels, _ = read_labels(write_labels(photo_folder, "photo\na_good.jpg\n"), card)
    report = evaluate(labels, check_many([photo_folder / "a_good.jpg"], card, FakeModel()), card)
    assert "Nothing to compare" in format_report(report)


def test_evaluate_command(full_card_file, photo_folder, capsys):
    labels = write_labels(photo_folder, f'photo,"{LIGHT}"\na_good.jpg,meets\nb_dark.png,meets\n')
    code = main(
        ["evaluate", str(labels), "--card", str(full_card_file), "-q", "--json"],
        model=ScoreByPhotoModel(),
    )
    assert code == 0
    assert json.loads(capsys.readouterr().out)["agree"] == 0.5
