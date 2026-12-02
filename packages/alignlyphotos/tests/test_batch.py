import csv
import time
from pathlib import Path

import pytest

from alignlyphotos import ModelUnavailable, check_many, find_photos, write_csv, write_html
from conftest import FakeModel, FlakyModel, ScoreByPhotoModel


def name(row):
    return Path(row["photo"]).name


def test_find_photos_reads_folders_and_files(photo_folder, tmp_path):
    extra = tmp_path / "extra.jpg"
    extra.write_bytes(b"x")
    found = find_photos([photo_folder, extra, photo_folder / "a_good.jpg"])
    assert [p.name for p in found] == ["a_good.jpg", "b_dark.png", "c_other.JPEG", "extra.jpg"]


def test_rows_keep_the_given_order(card, photo_folder):
    photos = find_photos([photo_folder])
    rows = check_many(photos, card, ScoreByPhotoModel(), workers=3)
    assert [r["photo"] for r in rows] == [str(p) for p in photos]
    levels = {name(r): r["result"].rule("Bright, natural light").level for r in rows}
    assert levels == {"a_good.jpg": "meets", "b_dark.png": "misses", "c_other.JPEG": "meets"}


def test_max_calls_caps_calls_across_photos(card, photo_folder):
    class SlowModel(FakeModel):
        now = most = 0

        def complete(self, *args, **kwargs):
            with self.lock:
                self.now += 1
                self.most = max(self.most, self.now)
            time.sleep(0.02)
            with self.lock:
                self.now -= 1
            return super().complete(*args, **kwargs)

    model = SlowModel()
    check_many(find_photos([photo_folder]), card, model, workers=3, max_calls=3)
    assert model.most == 3 and len(model.calls) == 12


def test_one_bad_photo_does_not_stop_the_rest(card, photo_folder):
    (photo_folder / "broken.jpg").write_bytes(b"not an image")
    rows = check_many(find_photos([photo_folder]), card, FakeModel())
    bad = [r for r in rows if not r["ok"]]
    assert [name(r) for r in bad] == ["broken.jpg"]
    assert "ImageRejected" in bad[0]["error"]
    assert sum(r["ok"] for r in rows) == 3


def test_missing_settings_stop_the_whole_run(card, photo_folder):
    model = FlakyModel([ModelUnavailable("not_configured")] * 20)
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


def test_csv_has_a_level_per_rule(card, photo_folder, tmp_path):
    (photo_folder / "broken.jpg").write_bytes(b"nope")
    rows = check_many(find_photos([photo_folder]), card, ScoreByPhotoModel())
    out = tmp_path / "out.csv"
    write_csv(rows, out, card)
    table = list(csv.DictReader(out.open(encoding="utf-8")))
    assert [r["status"] for r in table] == ["ok", "ok", "failed", "ok"]
    dark = next(r for r in table if r["photo"].endswith("b_dark.png"))
    assert (dark["misses"], dark["meets"], dark["Bright, natural light"]) == ("1", "2", "misses")
    assert table[0]["No illustration on the photo"] == "meets"
    assert table[2]["error"] and table[2]["Bright, natural light"] == ""


def test_html_report(card, photo_folder, tmp_path):
    (photo_folder / "broken.jpg").write_bytes(b"nope")
    model = FakeModel(levels={"bright_natural_light": "misses"})
    rows = check_many(find_photos([photo_folder]), card, model)
    rows[0] = {**rows[0], "photo": rows[0]["photo"]}
    out = tmp_path / "report.html"
    write_html(rows, out, title="<b>Brand</b>")
    page = out.read_text(encoding="utf-8")
    assert page.count("data:image/jpeg;base64,") == 3
    assert "1 misses" in page and "Not checked" in page
    assert "&lt;b&gt;Brand&lt;/b&gt;" in page and "<b>Brand</b>" not in page
    assert page.index("Seen for bright_natural_light.") < page.index("Seen for real_unposed")
