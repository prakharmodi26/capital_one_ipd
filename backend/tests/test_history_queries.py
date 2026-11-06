"""The history query: the filters of GET /history on real rows (ADR 0014)."""

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from modules.accounts.models import User
from modules.analysis.models import AnalysisRun
from modules.guidelines.models import GuidelineVersion
from modules.submissions import queries
from modules.submissions.models import ImageBlob, Submission

pytestmark = pytest.mark.django_db
Status = AnalysisRun.Status


@pytest.fixture
def world():
    """Two uploaders, two guideline versions and a helper that adds a photo with its runs."""
    ana = User.objects.create_user(email="ana@example.com", username="ana", password="pw-12345-xyz")
    ben = User.objects.create_user(email="ben@example.com", username="ben", password="pw-12345-xyz")
    versions = [
        GuidelineVersion.objects.create(
            sequence=n, markdown="# G", content_hash="h" * 64, contract_version="1", created_by=ana
        )
        for n in (1, 2)
    ]
    blob = ImageBlob.objects.create(
        sha256="a" * 64,
        original_key="originals/aa/a",
        mime_type="image/jpeg",
        size_bytes=10,
        width=1,
        height=1,
    )
    start = timezone.now() - timedelta(days=10)

    class World:
        pass

    world = World()
    world.ana, world.ben, world.versions, world.start = ana, ben, versions, start

    def add(name, *, day=0, owner=ana, source="live", batch_id=None, runs=((Status.QUEUED, 0),)):
        """A photo uploaded `day` days after `start`, with runs of (status, guideline index)."""
        created = start + timedelta(days=day)
        sub = Submission.objects.create(
            source=source,
            batch_id=batch_id,
            image_blob=blob,
            original_filename=name,
            uploaded_by=owner,
            created_at=created,
        )
        for number, (status, version) in enumerate(runs):
            AnalysisRun.objects.create(
                submission=sub,
                status=status,
                guideline_version=versions[version],
                created_at=created + timedelta(minutes=number),
            )
        return sub

    world.add = add
    return world


def names(filters=None):
    return [s.original_filename for s in queries.history(filters or {})]


def test_history_is_newest_first_and_leaves_out_photos_without_a_run(world):
    world.add("old.jpg", day=1)
    world.add("new.jpg", day=3)
    world.add("middle.jpg", day=2)
    world.add("draft.jpg", day=4, source="batch", runs=())
    assert names() == ["new.jpg", "middle.jpg", "old.jpg"]


def test_photos_uploaded_at_the_same_moment_have_a_stable_order(world):
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        world.add(name, day=1)
    first = names()
    assert sorted(first) == ["a.jpg", "b.jpg", "c.jpg"]
    assert names() == first


def test_filename_matches_any_part_ignoring_case_and_wildcards_are_literal(world):
    world.add("Spring_Campaign-01.JPG", day=1)
    world.add("summer.png", day=2)
    world.add("100%.png", day=3)
    assert names({"filename": "campaign"}) == ["Spring_Campaign-01.JPG"]
    assert names({"filename": ".PNG"}) == ["100%.png", "summer.png"]
    assert names({"filename": "%"}) == ["100%.png"]
    assert names({"filename": "_"}) == ["Spring_Campaign-01.JPG"]


def test_status_is_the_status_of_the_latest_run(world):
    world.add("retried.jpg", runs=[(Status.FAILED, 0), (Status.SUCCEEDED, 0)], day=1)
    world.add("broke-again.jpg", runs=[(Status.SUCCEEDED, 0), (Status.FAILED, 0)], day=2)
    world.add("waiting.jpg", runs=[(Status.QUEUED, 0)], day=3)
    assert names({"status": "succeeded"}) == ["retried.jpg"]
    assert names({"status": "failed"}) == ["broke-again.jpg"]
    assert names({"status": "queued"}) == ["waiting.jpg"]
    assert names({"status": "cancelled"}) == []


def test_uploader(world):
    world.add("a.jpg", owner=world.ana, day=1)
    world.add("b.jpg", owner=world.ben, day=2)
    assert names({"uploaded_by": world.ben.pk}) == ["b.jpg"]


def test_date_range_includes_the_start_and_excludes_the_end(world):
    for day in (1, 2, 3):
        world.add(f"day{day}.jpg", day=day)

    def day(n):
        return world.start + timedelta(days=n)

    assert names({"created_from": day(2)}) == ["day3.jpg", "day2.jpg"]
    assert names({"created_to": day(2)}) == ["day1.jpg"]
    assert names({"created_from": day(1), "created_to": day(3)}) == ["day2.jpg", "day1.jpg"]


def test_batch(world):
    batch = uuid.uuid4()
    world.add("in-batch.jpg", source="batch", batch_id=batch, day=1)
    world.add("other-batch.jpg", source="batch", batch_id=uuid.uuid4(), day=2)
    world.add("live.jpg", day=3)
    assert names({"batch_id": batch}) == ["in-batch.jpg"]


def test_guideline_version_is_the_one_the_latest_run_is_pinned_to(world):
    first, second = world.versions
    world.add("only-v1.jpg", runs=[(Status.SUCCEEDED, 0)], day=1)
    world.add("only-v2.jpg", runs=[(Status.SUCCEEDED, 1)], day=2)
    world.add("moved-to-v2.jpg", runs=[(Status.SUCCEEDED, 0), (Status.SUCCEEDED, 1)], day=3)
    assert names({"guideline_version_id": first.pk}) == ["only-v1.jpg"]
    assert names({"guideline_version_id": second.pk}) == ["moved-to-v2.jpg", "only-v2.jpg"]


def test_live_or_batch(world):
    world.add("live.jpg", day=1)
    world.add("batch.jpg", source="batch", day=2)
    assert names({"source": "live"}) == ["live.jpg"]
    assert names({"source": "batch"}) == ["batch.jpg"]


def test_filters_combine_with_and(world):
    world.add("spring-a.jpg", owner=world.ana, runs=[(Status.FAILED, 0)], day=1)
    world.add("spring-b.jpg", owner=world.ben, runs=[(Status.FAILED, 0)], day=2)
    world.add("spring-c.jpg", owner=world.ana, runs=[(Status.SUCCEEDED, 0)], day=3)
    world.add("autumn.jpg", owner=world.ana, runs=[(Status.FAILED, 0)], day=4)
    assert names({"filename": "spring", "status": "failed", "uploaded_by": world.ana.pk}) == [
        "spring-a.jpg"
    ]


def test_a_list_is_read_in_one_query(world, django_assert_num_queries):
    for number in range(5):
        world.add(f"p{number}.jpg", day=number)
    with django_assert_num_queries(1):
        rows = list(queries.history({}))
        assert [r.uploaded_by.username for r in rows] == ["ana"] * 5
        assert all(r.latest_run_id and r.latest_status for r in rows)
