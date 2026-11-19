import asyncio
import json
import time

import pytest

pytest.importorskip("mcp")

from brandcheck import mcp_server
from conftest import FakeModel, ScoreByPhotoModel

GUIDELINE = "# Lighting\n\nPhotos must be bright and readable.\n"


@pytest.fixture
def server_env(tmp_path, monkeypatch, card):
    monkeypatch.setenv("BRANDCHECK_HOME", str(tmp_path / "home"))
    reply = {k: card[k] for k in ("fields", "mood_axes", "not_compiled")}
    monkeypatch.setattr(mcp_server, "_get_model", lambda: ScoreByPhotoModel(card_replies=[reply]))
    guideline = tmp_path / "guideline.md"
    guideline.write_text(GUIDELINE)
    return guideline


def wait_for(job_text):
    job_id = job_text.split("job ")[1].split(")")[0]
    for _ in range(100):
        status = mcp_server.card_status(job_id)
        if not status.startswith("Still"):
            return status
        time.sleep(0.05)
    raise AssertionError("job never finished")


def test_make_review_edit_score(server_env, photo_folder):
    assert "No cards saved yet" in mcp_server.list_cards()
    status = wait_for(mcp_server.make_card(str(server_env), "Capital One"))
    assert "is ready" in status and "Brand palette compatibility" in status
    assert "confirm or change" in status
    assert mcp_server.list_cards().startswith("capital-one: 24 rules")

    edited = mcp_server.edit_card("capital-one", must_pass={"brand_palette_compatibility": False})
    assert "Saved." in edited
    assert "Must-pass: no" in mcp_server.show_card("capital-one", "brand_palette_compatibility")

    result = json.loads(mcp_server.check_photo(str(photo_folder / "b_dark.png"), "capital-one"))
    assert result["brand_match"] == 40
    assert result["must_pass_missed"][0]["name"] == "Clear focal point"
    assert "summary" in result

    folder = mcp_server.check_folder(str(photo_folder), "capital-one")
    assert folder.splitlines()[-1].startswith("b_dark.png: 40%")


def test_failed_job_is_reported(server_env, monkeypatch):
    monkeypatch.setattr(mcp_server, "_get_model", lambda: FakeModel(card_replies=["x", "y"]))
    status = wait_for(mcp_server.make_card(str(server_env), "broken"))
    assert status.startswith("Making the card failed")


def test_unknown_card(server_env):
    with pytest.raises(ValueError, match="list_cards"):
        mcp_server.show_card("nope")


def test_server_registers_every_tool():
    server = mcp_server.build_server()
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert names == {f.__name__ for f in mcp_server.TOOLS}


def test_tools_keep_their_arguments_and_give_clear_errors(
    monkeypatch, tmp_path, card, photo_folder
):
    for name in ("VISION_MODEL_BASE_URL", "VISION_MODEL_API_KEY", "VISION_MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BRANDCHECK_HOME", str(tmp_path))
    (tmp_path / "cards").mkdir()
    (tmp_path / "cards" / "brand.json").write_text(json.dumps(card))
    server = mcp_server.build_server()
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    schema = (
        tools["edit_card"].input_schema
        if hasattr(tools["edit_card"], "input_schema")
        else tools["edit_card"].inputSchema
    )
    assert set(schema["properties"]) == {"name", "weights", "must_pass"}
    with pytest.raises(Exception, match="set VISION_MODEL_BASE_URL"):
        asyncio.run(
            server.call_tool(
                "check_folder", {"folder_path": str(photo_folder), "card_name": "brand"}
            )
        )
    with pytest.raises(Exception, match="list_cards"):
        asyncio.run(server.call_tool("show_card", {"name": "nope"}))
