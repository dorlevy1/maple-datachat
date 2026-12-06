import os
from pathlib import Path

import cv2

from mdc.charwin import WindowReader


def test_finds_quest_window_in_progress_tab():
    f = cv2.imread(str(Path(__file__).parent / "data" / "quest_frame.png"))
    assert "quest" in WindowReader().find(f)


def test_resolve_quest_window_lines():
    os.environ.setdefault("DATACHAT_HOME", str(Path(__file__).parents[1] / "data"))
    from mdc.gamedata import GameData
    from mdc.questread import resolve
    gd = GameData()
    if not gd.chains:
        return        # no game data in this checkout
    data = {"list": ["JEllinia (2)", "Ronnie & the Fairies Buildi...", "Caretaker's Ledger", "Henesys (2)",
                     "Legend of the Snail", "Kerning City (1)", "[Construction Site B1] Wha..."],
            "detail": ["Ronnie & the Fairies Bui...", "Level 41 +", "Dragon Skin 2/ 10",
                       "Last Material Delivery for Building a New", "House"]}
    ids, pinned, qid, progress = resolve(gd, data, {})
    assert qid == 10209 and ids[0] == 10209 and progress == {"Dragon Skin": "2/10"}
    assert {10213, 10126, 10312} <= set(ids)


def test_item_options_from_quest_text():
    os.environ.setdefault("DATACHAT_HOME", str(Path(__file__).parents[1] / "data"))
    from mdc.gamedata import GameData
    gd = GameData()
    if 10213 not in gd.quests or 4031118 not in gd.items:
        return
    names = {o["map_name"] for o in gd.item_options(gd.items[4031118], gd.quests[10213])}
    assert "Tree Dungeon, Forest Up North VI" in names and "Tree Dungeon, Forest Up North VII" in names
    assert "Henesys" not in names
