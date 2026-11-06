"""GET /submissions, /submissions/{id} and /history read the database (ADR 0014)."""

import uuid
from datetime import timedelta

import pytest
from django.test import Client

from modules.analysis.models import AnalysisRun
from modules.guidelines.models import ActiveGuideline, GuidelineVersion
from tests.card_helpers import card_for
from tests.submission_helpers import Status, World
from tests.test_uploads import image_bytes, upload

API = "/api/v1"
ROW_FIELDS = {
    "id",
    "source",
    "batch_id",
    "original_filename",
    "uploaded_by",
    "primary_run_id",
    "latest_run_id",
    "status",
    "error_code",
    "error_message",
    "can_retry",
    "version",
    "created_at",
}


@pytest.fixture
def world(db):
    return World()


def sign_in(world, user):
    client = Client()
    response = client.post(
        f"{API}/auth/login",
        {"email": user.email, "password": world.PASSWORD},
        content_type="application/json",
    )
    assert response.status_code == 200
    return client


@pytest.fixture
def ben(world):
    return sign_in(world, world.ben)


def rows(response):
    assert response.status_code == 200, response.content
    return response.json()["data"]


def names(response):
    return [row["original_filename"] for row in rows(response)]


# --- permissions ------------------------------------------------------------


@pytest.mark.parametrize("path", ["/submissions", f"/submissions/{uuid.uuid4()}", "/history"])
def test_reading_needs_a_session(db, path):
    assert Client().get(f"{API}{path}").status_code == 401


def test_everyone_signed_in_sees_every_photo_whoever_uploaded_it(world, ben):
    photo = world.add("ana-photo.jpg", owner=world.ana)
    assert names(ben.get(f"{API}/submissions")) == ["ana-photo.jpg"]
    assert names(ben.get(f"{API}/history")) == ["ana-photo.jpg"]
    assert ben.get(f"{API}/submissions/{photo.pk}").status_code == 200


# --- the list -----------------------------------------------------------------


def test_the_list_has_the_contract_fields_and_no_verdict(world, ben):
    photo = world.add("a.jpg", runs=[(Status.SUCCEEDED, 0)])
    row = rows(ben.get(f"{API}/submissions"))[0]
    assert set(row) == ROW_FIELDS
    assert row["id"] == str(photo.pk)
    assert row["status"] == "succeeded"
    assert row["latest_run_id"] == str(photo.runs.get().pk)
    assert row["error_code"] is None and row["can_retry"] is None
    assert row["source"] == "live" and row["batch_id"] is None
    assert row["version"] == 1


def test_uploaded_by_is_the_uploader_id_and_username(world, ben):
    world.add("ana.jpg", owner=world.ana, day=1)
    world.add("ben.jpg", owner=world.ben, day=2)
    uploaders = {r["original_filename"]: r["uploaded_by"] for r in rows(ben.get(f"{API}/history"))}
    assert uploaders == {
        "ana.jpg": {"id": str(world.ana.pk), "username": "ana"},
        "ben.jpg": {"id": str(world.ben.pk), "username": "ben"},
    }


def test_the_list_is_newest_first_and_leaves_out_photos_without_a_run(world, ben):
    world.add("old.jpg", day=1)
    world.add("new.jpg", day=3)
    world.add("draft.jpg", day=4, source="batch", batch_id=uuid.uuid4(), runs=())
    assert names(ben.get(f"{API}/submissions")) == ["new.jpg", "old.jpg"]


def test_the_row_describes_the_latest_run_and_the_primary_run_is_the_pointer(world, ben):
    photo = world.add("a.jpg", runs=[(Status.SUCCEEDED, 0), (Status.QUEUED, 0)])
    first, latest = photo.runs.order_by("created_at")
    photo.primary_analysis_run = first
    photo.save()
    row = rows(ben.get(f"{API}/submissions"))[0]
    assert row["status"] == "queued"
    assert row["latest_run_id"] == str(latest.pk)
    assert row["primary_run_id"] == str(first.pk)


def test_the_list_has_pages(world, ben):
    for day in range(5):
        world.add(f"p{day}.jpg", day=day)
    first = ben.get(f"{API}/submissions?page_size=2").json()
    assert [r["original_filename"] for r in first["data"]] == ["p4.jpg", "p3.jpg"]
    assert first["pagination"] == {"page": 1, "page_size": 2, "total_items": 5, "total_pages": 3}
    last = ben.get(f"{API}/submissions?page_size=2&page=3").json()
    assert [r["original_filename"] for r in last["data"]] == ["p0.jpg"]


# --- one photo ----------------------------------------------------------------


def test_detail_is_the_same_row(world, ben):
    photo = world.add("a.jpg", owner=world.ana, runs=[(Status.PROCESSING, 0)])
    detail = ben.get(f"{API}/submissions/{photo.pk}").json()["data"]
    assert set(detail) == ROW_FIELDS
    assert detail["uploaded_by"]["username"] == "ana"
    assert detail["status"] == "processing"
    assert not {key for key in detail if "verdict" in key}


def test_a_photo_in_a_draft_batch_has_a_detail_but_no_run(world, ben):
    photo = world.add("draft.jpg", source="batch", batch_id=uuid.uuid4(), runs=())
    detail = ben.get(f"{API}/submissions/{photo.pk}").json()["data"]
    assert detail["latest_run_id"] is None and detail["status"] is None
    assert detail["primary_run_id"] is None


def test_an_unknown_photo_is_404(world, ben):
    assert ben.get(f"{API}/submissions/{uuid.uuid4()}").status_code == 404


# --- history filters over HTTP ---------------------------------------------------


def test_history_filters(world, ben):
    batch = uuid.uuid4()
    world.add("spring-a.jpg", owner=world.ana, runs=[(Status.FAILED, 0)], day=1)
    world.add("spring-b.jpg", owner=world.ben, runs=[(Status.SUCCEEDED, 1)], day=2)
    world.add(
        "autumn.jpg",
        owner=world.ana,
        source="batch",
        batch_id=batch,
        runs=[(Status.SUCCEEDED, 0)],
        day=3,
    )

    def history(query):
        return names(ben.get(f"{API}/history?{query}"))

    assert history("filename=SPRING") == ["spring-b.jpg", "spring-a.jpg"]
    assert history("status=failed") == ["spring-a.jpg"]
    assert history(f"uploaded_by={world.ana.pk}") == ["autumn.jpg", "spring-a.jpg"]
    assert history(f"batch_id={batch}") == ["autumn.jpg"]
    assert history(f"guideline_version_id={world.versions[1].pk}") == ["spring-b.jpg"]
    assert history("source=batch") == ["autumn.jpg"]
    assert history("source=live") == ["spring-b.jpg", "spring-a.jpg"]
    assert history("filename=spring&status=succeeded&uploaded_by=" + str(world.ben.pk)) == [
        "spring-b.jpg"
    ]


def test_history_date_range(world, ben):
    for day in (1, 2, 3):
        world.add(f"day{day}.jpg", day=day)
    stamp = (world.start + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    assert names(ben.get(f"{API}/history", {"created_from": stamp})) == ["day3.jpg", "day2.jpg"]
    assert names(ben.get(f"{API}/history", {"created_to": stamp})) == ["day1.jpg"]


@pytest.mark.parametrize(
    "query",
    [
        "status=bogus",
        "uploaded_by=nobody",
        "batch_id=1",
        "guideline_version_id=x",
        "source=zip",
        "created_from=yesterday",
    ],
)
def test_a_bad_filter_value_is_400(world, ben, query):
    response = ben.get(f"{API}/history?{query}")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_history_has_pages_and_the_filters_count_only_matches(world, ben):
    for day in range(4):
        world.add(f"keep{day}.jpg", day=day)
    world.add("other.jpg", day=9)
    page = ben.get(f"{API}/history?filename=keep&page_size=3").json()
    assert len(page["data"]) == 3
    assert page["pagination"]["total_items"] == 4 and page["pagination"]["total_pages"] == 2


def test_the_list_costs_a_fixed_number_of_queries(world, ben, django_assert_max_num_queries):
    for day in range(6):
        world.add(f"p{day}.jpg", day=day)
    # session, user, count, rows: the same however many photos there are
    with django_assert_max_num_queries(5):
        assert len(rows(ben.get(f"{API}/history"))) == 6


# --- the runs of one photo ----------------------------------------------------------


def test_the_runs_of_a_photo_are_newest_first_in_the_run_shape(world, ben):
    photo = world.add("a.jpg", runs=[(Status.FAILED, 0), (Status.SUCCEEDED, 1)])
    older, newer = photo.runs.order_by("created_at")
    older.error_code = "model_timeout"
    older.save()
    data = rows(ben.get(f"{API}/submissions/{photo.pk}/runs"))
    assert [r["id"] for r in data] == [str(newer.pk), str(older.pk)]
    assert [r["status"] for r in data] == ["succeeded", "failed"]
    assert all(r["submission_id"] == str(photo.pk) for r in data)
    assert data[0]["provenance"]["guideline_sequence"] == 2
    assert data[1]["provenance"]["guideline_sequence"] == 1
    assert data[1]["error_code"] == "model_timeout" and data[1]["can_retry"] is True
    assert not {key for run in data for key in run if "verdict" in key}


def test_the_runs_of_another_photo_are_not_mixed_in(world, ben):
    one = world.add("one.jpg", day=1)
    world.add("two.jpg", day=2)
    assert len(rows(ben.get(f"{API}/submissions/{one.pk}/runs"))) == 1


@pytest.mark.parametrize("suffix", ["runs", "download", "thumbnail"])
def test_an_unknown_photo_has_no_runs_download_or_thumbnail(world, ben, suffix):
    assert ben.get(f"{API}/submissions/{uuid.uuid4()}/{suffix}").status_code == 404


@pytest.mark.parametrize("suffix", ["runs", "download", "thumbnail"])
def test_the_photo_endpoints_need_a_session(world, suffix):
    photo = world.add("a.jpg")
    assert Client().get(f"{API}/submissions/{photo.pk}/{suffix}").status_code == 401


# --- failures on the rows ---------------------------------------------------------------


def test_a_failed_photo_carries_the_failure_of_its_latest_run(world, ben):
    photo = world.add("a.jpg", runs=[(Status.FAILED, 0)])
    AnalysisRun.objects.filter(submission=photo).update(error_code="model_output_too_long")
    history = rows(ben.get(f"{API}/history"))[0]
    detail = ben.get(f"{API}/submissions/{photo.pk}").json()["data"]
    for row in (history, detail):
        assert row["error_code"] == "model_output_too_long"
        assert row["error_message"] and row["can_retry"] is False


def test_a_retried_photo_shows_no_failure_while_its_new_run_is_waiting(world, ben):
    photo = world.add("a.jpg", runs=[(Status.FAILED, 0), (Status.QUEUED, 0)])
    AnalysisRun.objects.filter(submission=photo, status=Status.FAILED).update(
        error_code="model_busy"
    )
    row = rows(ben.get(f"{API}/submissions"))[0]
    assert row["status"] == "queued"
    assert (row["error_code"], row["error_message"], row["can_retry"]) == (None, None, None)


# --- a real upload, end to end ------------------------------------------------------------


@pytest.fixture
def with_active_guideline(world):
    markdown = "# Photos\n- Use daylight."
    version = GuidelineVersion.objects.create(
        sequence=3,
        markdown=markdown,
        content_hash="c" * 64,
        contract_version="1",
        answer_card=card_for(markdown),
        created_by=world.admin,
    )
    ActiveGuideline.objects.create(pk=1, guideline_version=version)
    return version


def test_an_uploaded_photo_is_listed_with_its_uploader_and_can_be_read_back(
    world, with_active_guideline
):
    ana = sign_in(world, world.ana)
    ben = sign_in(world, world.ben)
    data = image_bytes()
    response = ana.post(
        f"{API}/submissions",
        {"file": upload("harbor.png", data, "image/png"), "context": "Is it bright enough?"},
    )
    assert response.status_code == 202
    ids = response.json()["data"]

    for client in (ana, ben):  # everyone signed in sees it
        row = rows(client.get(f"{API}/history"))[0]
        assert row["id"] == ids["submission_id"] and row["latest_run_id"] == ids["run_id"]
        assert row["original_filename"] == "harbor.png" and row["source"] == "live"
        assert row["uploaded_by"] == {"id": str(world.ana.pk), "username": "ana"}
        assert row["status"] == "queued"
    assert names(ben.get(f"{API}/history?uploaded_by={world.ana.pk}")) == ["harbor.png"]
    assert names(ben.get(f"{API}/history?uploaded_by={world.ben.pk}")) == []
    assert names(ben.get(f"{API}/history?filename=HARB&status=queued&source=live")) == [
        "harbor.png"
    ]
    assert names(ben.get(f"{API}/history?guideline_version_id={with_active_guideline.pk}")) == [
        "harbor.png"
    ]

    runs = rows(ben.get(f"{API}/submissions/{ids['submission_id']}/runs"))
    assert [r["id"] for r in runs] == [ids["run_id"]]
    assert runs[0]["context"] == "Is it bright enough?"
    assert runs[0]["provenance"]["guideline_version_id"] == str(with_active_guideline.pk)

    original = ben.get(f"{API}/submissions/{ids['submission_id']}/download")
    assert b"".join(original.streaming_content) == data
    thumbnail = ben.get(f"{API}/submissions/{ids['submission_id']}/thumbnail")
    assert thumbnail["Content-Type"] == "image/jpeg"
    assert b"".join(thumbnail.streaming_content).startswith(b"\xff\xd8")


def test_an_uploaded_photo_detail_names_its_uploader(world, with_active_guideline):
    ana = sign_in(world, world.ana)
    ben = sign_in(world, world.ben)
    response = ana.post(
        f"{API}/submissions", {"file": upload("dock.png", image_bytes(), "image/png")}
    )
    assert response.status_code == 202
    submission_id = response.json()["data"]["submission_id"]

    for client in (ana, ben):
        detail = client.get(f"{API}/submissions/{submission_id}").json()["data"]
        assert detail["uploaded_by"] == {"id": str(world.ana.pk), "username": "ana"}
