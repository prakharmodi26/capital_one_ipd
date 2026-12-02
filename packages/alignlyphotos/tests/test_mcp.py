import asyncio
import json

import pytest

pytest.importorskip("mcp")

from alignlyphotos import mcp_server  # noqa: E402  only when mcp is installed
from conftest import CARD_FILE, ScoreByPhotoModel  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("ALIGNLYPHOTOS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(mcp_server, "_get_model", ScoreByPhotoModel)
    return tmp_path / "home"


def test_list_and_check(home, photo_folder):
    assert "No cards yet" in mcp_server.list_cards()
    (home / "cards").mkdir(parents=True)
    (home / "cards" / "capital-one.py").write_text(CARD_FILE)
    (home / "cards" / "broken.py").write_text("card = 1\n")
    listing = mcp_server.list_cards()
    assert "capital-one (Test brand): 1 rules: Bright, natural light" in listing
    assert "broken: could not be read" in listing

    result = json.loads(mcp_server.check_photo(str(photo_folder / "b_dark.png"), "Capital One"))
    assert result["rules"] == [
        {
            "rule": "Bright, natural light",
            "level": "misses",
            "justification": "The photo is almost black.",
        }
    ]
    folder = mcp_server.check_folder(str(photo_folder), "capital-one")
    assert "b_dark.png: misses Bright, natural light; mixed none" in folder.splitlines()


def test_cards_load_only_from_the_cards_folder(home, tmp_path, photo_folder):
    outside = tmp_path / "evil.py"
    outside.write_text("raise SystemExit('ran')\n")
    for name in (str(outside), "../evil", "nope"):
        with pytest.raises(ValueError, match="list_cards"):
            mcp_server.check_photo(str(photo_folder / "a_good.jpg"), name)


def test_server_registers_every_tool():
    server = mcp_server.build_server()
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {f.__name__ for f in mcp_server.TOOLS}


def test_tools_give_clear_errors(monkeypatch, tmp_path, photo_folder):
    for var in ("VISION_MODEL_BASE_URL", "VISION_MODEL_API_KEY", "VISION_MODEL_NAME"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ALIGNLYPHOTOS_HOME", str(tmp_path))
    (tmp_path / "cards").mkdir()
    (tmp_path / "cards" / "brand.py").write_text(CARD_FILE)
    server = mcp_server.build_server()
    with pytest.raises(Exception, match="set VISION_MODEL_BASE_URL"):
        asyncio.run(
            server.call_tool(
                "check_folder", {"folder_path": str(photo_folder), "card_name": "brand"}
            )
        )
    with pytest.raises(Exception, match="list_cards"):
        asyncio.run(server.call_tool("check_photo", {"photo_path": "x.jpg", "card_name": "nope"}))
