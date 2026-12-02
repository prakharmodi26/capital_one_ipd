"""The shared scorer is plain Python: it runs without Django and judges a photo end to end."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from alignlyphotos import scorer as rule_scorer

from tests.card_helpers import KIND, RULE_IDS, SAMPLE_CARD


def test_the_scorer_imports_no_django_database_or_celery():
    banned = "('django', 'celery', 'psycopg', 'redis', 'openai')"
    code = (
        "import sys; import alignlyphotos.scorer; "
        f"print([m for m in sys.modules if m.split('.')[0] in {banned}])"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
        env={"PATH": ""},
    )
    assert out.stdout.strip() == "[]"


def test_score_photo_runs_every_call_and_reads_levels():
    sent = []

    def call(request):
        sent.append(request)
        if request.key == rule_scorer.KINDS:
            data = {KIND: "no"}
        else:
            data = {i: {"justification": f"Saw {i}.", "level": "misses"} for i in request.rule_ids}
        return SimpleNamespace(content=json.dumps(data), finish_reason="stop")

    answers, replies = rule_scorer.score_photo(SAMPLE_CARD, "data:image/jpeg;base64,x", call)
    assert len(sent) == len(replies) == 1 + len(RULE_IDS)
    assert {r.schema_name for r in sent} == {"picture_kinds", "rule_answers"}
    assert [a["level"] for a in answers] == ["misses", "not_applicable", "misses"]
    assert answers[1]["decided_by"] == "picture_kind_check"

    grouped, _ = rule_scorer.score_photo(SAMPLE_CARD, "x", call, rules_per_call=0)
    assert [a["id"] for a in grouped] == RULE_IDS
    assert sum(1 for r in sent[len(replies) :] if r.key != rule_scorer.KINDS) == 1


def test_rule_ids_match_the_editor():
    used = set()
    assert rule_scorer.rule_id("Bright, natural light", used) == "bright_natural_light"
    assert rule_scorer.rule_id("Bright, natural light", used) == "bright_natural_light_2"
    assert rule_scorer.rule_id("Éclair 1", used) == "eclair_1"
    assert rule_scorer.rule_id("1", used) == "rule_1"
    assert rule_scorer.rule_id("!", used) == "rule"
