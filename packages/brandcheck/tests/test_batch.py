import csv

import pytest

from brandcheck import ModelUnavailable, check_many, find_photos, write_csv, write_html
from brandcheck.check import check_photo
from conftest import FakeModel, FlakyModel, ScoreByPhotoModel


def test_find_photos_reads_folders_and_files(photo_folder, tmp_path):
    extra = tmp_path / "extra.jpg"
    extra.write_bytes(b"x")
    found = find_photos([photo_folder, extra, photo_folder / "a_good.jpg"])
    assert [p.name for p in found] == ["a_good.jpg", "b_dark.png", "c_other.JPEG", "extra.jpg"]


def test_rows_keep_the_given_order(card, photo_folder):
    photos = find_photos([photo_folder])
    rows = check_many(photos, card, ScoreByPhotoModel(), workers=3)
    assert [r["photo"] for r in rows] == [str(p) for p in photos]
    scores = {
        r["photo"].rsplit("/", 1)[-1].rsplit("\\", 1)[-1]: r["result"]["brand_score"]["score"]
        for r in rows
    }
    assert scores["a_good.jpg"] == 100
    assert scores["b_dark.png"] == 40


def test_one_bad_photo_does_not_stop_the_rest(card, photo_folder):
    (photo_folder / "broken.jpg").write_bytes(b"not an image")
    rows = check_many(find_photos([photo_folder]), card, FakeModel())
    bad = [r for r in rows if not r["ok"]]
    assert len(bad) == 1 and "broken.jpg" in bad[0]["photo"]
    assert "ImageRejected" in bad[0]["error"]
    assert sum(r["ok"] for r in rows) == 3


def test_missing_settings_stop_the_whole_run(card, photo_folder):
    model = FlakyModel([ModelUnavailable("not_configured")] * 10)
    with pytest.raises(ModelUnavailable):
        check_many(find_photos([photo_folder]), card, model, workers=1)


def test_progress_is_reported_for_every_photo(card, photo_folder):
    seen = []
    check_many(
        find_photos([photo_folder]),
        card,
        FakeModel(),
        on_result=lambda row, done, total: seen.append((done, total)),
    )
    assert sorted(seen) == [(1, 3), (2, 3), (3, 3)]


def test_csv_best_first_failures_last(card, photo_folder, tmp_path):
    (photo_folder / "broken.jpg").write_bytes(b"nope")
    rows = check_many(find_photos([photo_folder]), card, ScoreByPhotoModel())
    out = tmp_path / "out.csv"
    write_csv(rows, out, card)
    table = list(csv.DictReader(out.open(encoding="utf-8")))
    assert [r["status"] for r in table] == ["ok", "ok", "ok", "failed"]
    assert table[0]["brand_score"] == "100"
    dark = next(r for r in table if r["photo"].endswith("b_dark.png"))
    assert dark["brand_score"] == "40"
    assert dark["capped"] == "yes"
    assert dark["must_pass_missed"] == "Clear focal point"
    assert dark["clear_focal_point"] == "25"
    assert table[0]["aerial_photo_orientation"] == "100"


def test_cache_skips_the_model_second_time(card, photo_bytes, tmp_path):
    first = FakeModel()
    a = check_photo(photo_bytes, card, first, cache_dir=tmp_path / "cache")
    second = FakeModel()
    b = check_photo(photo_bytes, card, second, cache_dir=tmp_path / "cache")
    assert a["cached"] is False and b["cached"] is True
    assert second.calls == []
    assert a["brand_score"] == b["brand_score"]


def test_cache_misses_when_anything_changes(card, photo_bytes, tmp_path):
    cache = tmp_path / "cache"
    check_photo(photo_bytes, card, FakeModel(), cache_dir=cache)
    model = FakeModel()
    check_photo(photo_bytes, card, model, cache_dir=cache, user_context="live event")
    assert model.calls  # different context, scored again
    card["fields"][0]["weight"] = "low"
    model = FakeModel()
    check_photo(photo_bytes, card, model, cache_dir=cache)
    assert model.calls  # different card, scored again


def test_broken_cache_file_is_ignored(card, photo_bytes, tmp_path):
    cache = tmp_path / "cache"
    check_photo(photo_bytes, card, FakeModel(), cache_dir=cache)
    for f in cache.iterdir():
        f.write_text("{broken")
    result = check_photo(photo_bytes, card, FakeModel(), cache_dir=cache)
    assert result["cached"] is False


def test_html_report(card, photo_folder, tmp_path):
    (photo_folder / "broken.jpg").write_bytes(b"nope")
    model = ScoreByPhotoModel()
    rows = check_many(find_photos([photo_folder]), card, model, summary=True)
    rows[0]["result"]["answers"][0]["evidence"] = "<script>alert(1)</script>"
    out = tmp_path / "report.html"
    write_html(rows, out)
    page = out.read_text(encoding="utf-8")
    assert page.count("data:image/jpeg;base64,") == 3
    assert "100%" in page and "40%" in page and "Not scored" in page
    assert "Capped from" in page and "Must-pass missed: Clear focal point" in page
    assert "<script>alert" not in page and "&lt;script&gt;" in page
    assert page.index("a_good.jpg") < page.index("b_dark.png") < page.index("broken.jpg")


def test_capped_score_is_never_green():
    from brandcheck.report import _band

    assert _band(80) == "high"
    assert _band(80, capped=True) == "mid"
    assert _band(40, capped=True) == "low"
