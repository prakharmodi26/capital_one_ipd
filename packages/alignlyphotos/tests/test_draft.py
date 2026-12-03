import json
import zipfile
from pathlib import Path

import pytest

from alignlyphotos import TEMPLATE, DraftFailed, draft_card, load_card, read_guideline
from alignlyphotos.cli import main
from alignlyphotos.draft import DRAFT_SCHEMA, SYSTEM, card_from_draft, draft_card_dict
from alignlyphotos.model import ModelReply

GOOD = {
    "rules": [
        {
            "name": "Bright, natural light",
            "applies_to": "every photo",
            "meets": ["The scene is bright."],
            "misses": ["The scene is dark."],
            "mixed": [],
            "not_a_fault": [],
        },
        {
            "name": "Real moments",
            "applies_to": "lifestyle photos of people",
            "meets": ["People are busy."],
            "misses": ["People pose."],
            "mixed": ["One person poses."],
            "not_a_fault": ["A glance is fine."],
        },
    ]
}
BAD = {"rules": [{**GOOD["rules"][0], "misses": []}]}


class DraftModel:
    """Returns the replies in order and records every call."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages, schema, **kwargs):
        self.calls.append({"messages": messages, "schema": schema, **kwargs})
        reply = self.replies.pop(0)
        content = reply if isinstance(reply, str) else json.dumps(reply)
        return ModelReply(content=content, requested_model="m", returned_model="m")


def test_draft_makes_a_card_with_ids_and_applicability():
    model = DraftModel(GOOD)
    result = draft_card_dict("Use bright light. Avoid posing.", model)
    assert result["attempts"] == 1
    rules = result["card"]["rules"]
    assert [r["id"] for r in rules] == ["bright_natural_light", "real_moments"]
    assert rules[0]["applies_to"] is None  # "every photo" is stored as null
    call = model.calls[0]
    assert call["messages"][0] == {"role": "system", "content": SYSTEM}
    assert call["schema"] == DRAFT_SCHEMA and call["name"] == "answer_card"
    assert "Use bright light." in call["messages"][1]["content"]


def test_draft_retries_with_the_problems_then_fails():
    model = DraftModel("not json", GOOD)
    assert draft_card_dict("text", model)["attempts"] == 2
    assert "not valid JSON" in model.calls[1]["messages"][1]["content"]

    with pytest.raises(DraftFailed) as caught:
        draft_card_dict("text", DraftModel(BAD, BAD))
    assert caught.value.problems == ["rules/0/misses: [] should be non-empty"]
    with pytest.raises(ValueError, match="longer than"):
        draft_card_dict("x" * 60_001, DraftModel())


def test_card_from_draft_refuses_a_broken_shape():
    assert card_from_draft([]) == (None, ["model output was not a JSON object with a rules list"])
    assert card_from_draft({"rules": [{"name": "x"}]})[1] == ["model output broke the rule shape"]


def test_draft_card_returns_a_card():
    card = draft_card("text", DraftModel(GOOD), name="Brand")
    assert card.name == "Brand" and [r.name for r in card.rules] == [
        "Bright, natural light",
        "Real moments",
    ]


def _docx(path, paragraphs):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = ""
    for style, text in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body += f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{body}</w:body></w:document>")


def _pdf(path, text):
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    path.write_bytes(out)


def test_read_guideline_reads_word_pdf_and_text(tmp_path):
    _docx(tmp_path / "g.docx", [("Heading1", "Lighting"), ("", "Use bright light.")])
    assert read_guideline(tmp_path / "g.docx") == "# Lighting\nUse bright light."
    _pdf(tmp_path / "g.pdf", "Use bright natural light.")
    assert "Use bright natural light." in read_guideline(tmp_path / "g.pdf")
    (tmp_path / "g.txt").write_text("plain", encoding="utf-8")
    assert read_guideline(tmp_path / "g.txt") == "plain"
    (tmp_path / "g.rtf").write_text("x")
    with pytest.raises(ValueError, match="can't read g.rtf"):
        read_guideline(tmp_path / "g.rtf")
    (tmp_path / "empty.txt").write_text("  ")
    with pytest.raises(ValueError, match="no text found"):
        read_guideline(tmp_path / "empty.txt")


def test_new_card_writes_the_template(tmp_path, capsys):
    out = tmp_path / "brand.md"
    assert main(["new-card", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == TEMPLATE
    assert main(["new-card", str(out)]) == 1
    assert "already exists" in capsys.readouterr().err
    assert main(["new-card", str(out), "--force"]) == 0


def test_make_card_builds_a_formatted_guideline_without_ai(tmp_path, capsys):
    guideline = tmp_path / "rules.md"
    guideline.write_text(
        "# Brand\n\n## Light\n- Meets: Bright.\n- Misses: Dark.\n", encoding="utf-8"
    )
    model = DraftModel()  # no replies: a model call would fail
    assert main(["make-card", str(guideline)], model=model) == 0
    out = capsys.readouterr().out
    assert "Built by plain code" in out and model.calls == []
    card = load_card(tmp_path / "rules-card.md")
    assert card.name == "Brand" and card.rules[0].misses == ("Dark.",)


def test_make_card_drafts_any_other_guideline_with_ai(tmp_path, capsys):
    _docx(tmp_path / "brand.docx", [("Heading1", "Brand"), ("", "Use bright light. Avoid posing.")])
    model = DraftModel(GOOD)
    out_file = tmp_path / "card.md"
    assert main(["make-card", str(tmp_path / "brand.docx"), "-o", str(out_file)], model=model) == 0
    captured = capsys.readouterr()
    assert "not in the rules format" in captured.err
    assert "Drafted with AI" in captured.out
    assert "Use bright light. Avoid posing." in model.calls[0]["messages"][1]["content"]
    assert [r.name for r in load_card(out_file).rules] == ["Bright, natural light", "Real moments"]


def test_make_card_ai_flag_and_errors(tmp_path, capsys):
    guideline = tmp_path / "rules.md"
    guideline.write_text("## Light\n- Meets: Bright.\n- Misses: Dark.\n", encoding="utf-8")
    model = DraftModel(GOOD)
    assert main(["make-card", str(guideline), "--ai"], model=model) == 0
    assert len(model.calls) == 1 and "--ai was given" in capsys.readouterr().err

    assert main(["make-card", str(guideline), "-o", str(guideline)]) == 1
    assert "different file" in capsys.readouterr().err
    assert main(["make-card", str(tmp_path / "x.md"), "--ai"], model=DraftModel(BAD, BAD)) == 1
    assert "no guideline file" in capsys.readouterr().err
    assert main(["make-card", str(guideline), "--ai"], model=DraftModel(BAD, BAD)) == 1
    assert "not a valid card after two tries" in capsys.readouterr().err


APP_COMPILER = (
    Path(__file__).resolve().parents[3] / "backend" / "modules" / "guidelines" / "compiler.py"
)


@pytest.mark.skipif(not APP_COMPILER.is_file(), reason="needs the Alignly repo checkout")
def test_draft_prompt_is_the_same_as_the_apps():
    """The package keeps its own copy of the app's AI draft. This fails if the two drift."""
    import ast

    from alignlyphotos import draft, scorer

    source = APP_COMPILER.read_text(encoding="utf-8")
    values = {
        node.targets[0].id: node.value
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    assert ast.literal_eval(values["SYSTEM"]) == draft.SYSTEM
    assert ast.literal_eval(values["MAX_MARKDOWN_CHARS"]) == draft.MAX_GUIDELINE_CHARS
    assert ast.literal_eval(values["MAX_OUTPUT_TOKENS"]) == draft.MAX_OUTPUT_TOKENS
    schema_code = source[source.index("_text = ") : source.index("SYSTEM = ")]
    names = {"cards": scorer}
    exec(schema_code, names)  # the app builds its schema from the same scorer constants
    assert names["DRAFT_SCHEMA"] == draft.DRAFT_SCHEMA


def test_template_is_the_same_as_the_apps():
    app = Path(__file__).resolve().parents[3] / "frontend" / "src" / "guidelineTemplate.js"
    if not app.is_file():
        pytest.skip("needs the Alignly repo checkout")
    import re

    text = re.search(r"GUIDELINE_TEMPLATE = `(.*)`;", app.read_text(encoding="utf-8"), re.S)
    assert text.group(1) == TEMPLATE
