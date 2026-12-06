import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mdc import parsers  # noqa: E402
from mdc.dedupe import new_lines  # noqa: E402
from mdc.parsers import ExpBar  # noqa: E402
from mdc.stats import Session, rank_channels  # noqa: E402


def test_expbar():
    assert parsers.parse_expbar("EXP. 15,712 [33.28%]") == ExpBar(15712, 33.28)
    assert parsers.parse_expbar("EXP 24855 (20.25%)") == ExpBar(24855, 20.25)
    assert parsers.parse_expbar("EXP. 1O,7l2 [33.28%]") == ExpBar(10712, 33.28)  # OCR O/l slips
    assert parsers.parse_expbar("HP 584/584") is None


def test_pickups():
    assert parsers.parse_pickup("Recibiste Mesos (+33)").value == 33
    assert parsers.parse_pickup("You have gained mesos (+1,204)").value == 1204
    assert parsers.parse_pickup("+47 Mesos").value == 47
    e = parsers.parse_pickup("Ganaste EXP (+41)")
    assert (e.kind, e.value) == ("exp", 41)
    e = parsers.parse_pickup("You have gained an item (Green Mushroom Cap)")
    assert e.kind == "drop" and "Green Mushroom" in e.text


def test_chat_classify():
    assert parsers.parse_chat("ChefJeff: [Korean Fan] S>K FAN +8 ATT Offer").channel == "trade"
    assert parsers.parse_chat("ih8computers: may the force be with sir patrick stewart").channel == "global"
    assert parsers.parse_chat("[Friend] dewii inició sesión.").channel == "friend"
    assert parsers.parse_chat("GoldenAhead : Sell GFA 60%, 90ok, dm me").channel == "trade"


def test_dedupe_scroll_and_repeats():
    a = ["x: hi", "y: s>claw", "z: lol"]
    b = ["y: s>claw", "z: lol", "w: new one"]
    assert new_lines(a, b) == ["w: new one"]
    # the same ad posted again must not be swallowed
    c = ["z: lol", "w: new one", "y: s>claw"]
    assert new_lines(b, c) == ["y: s>claw"]
    # OCR jitter on the overlap still matches
    d = ["z: 1ol", "w: new one", "y: s>claw", "q: hey"]
    assert new_lines(c, d) == ["q: hey"]
    assert new_lines([], ["a"]) == ["a"]


def test_session_exp_and_levelup():
    s = Session(idle_pause=30)
    t = 1000.0
    for r in [ExpBar(15528, 33.0), ExpBar(15528, 33.0)]:  # confirm baseline
        s.feed_bar(r, t)
    assert s.feed_bar(ExpBar(15554, 33.06), t + 1) == 0   # first sighting, unconfirmed
    assert s.feed_bar(ExpBar(15554, 33.06), t + 2) == 26
    assert s.feed_bar(ExpBar(99999, 50.0), t + 3) == 0    # one-off misread...
    assert s.feed_bar(ExpBar(15579, 33.11), t + 4) == 0   # ...is dropped
    assert s.feed_bar(ExpBar(15579, 33.11), t + 5) == 25
    # level up: bar ~47,050; from 46,900 (99.68%) to 120 (0.2%)
    s2 = Session()
    for _ in range(2):
        s2.feed_bar(ExpBar(46900, 99.68), t)
    s2.feed_bar(ExpBar(120, 0.2), t + 1)
    gain = s2.feed_bar(ExpBar(120, 0.2), t + 2)
    assert 250 < gain < 300


def test_rank_channels():
    import time
    now = time.time()
    rows = [(1, 7, now - 60, 6.0), (2, 1, now - 120, None), (3, 0, now - 7200, 4.0)]
    order = [p.channel for p in rank_channels(rows, 5)]
    assert order[:2] == [2, 1]          # fresh, fewest players first
    assert order[2:4] == [4, 5]         # never seen
    assert order[-1] == 3               # stale


def test_planner_math():
    from mdc.planner import drop_odds, kills_for_chance, kills_to_level, parse_rate
    assert parse_rate("1/500") == parse_rate("0.2%") == parse_rate("500") == 0.002
    assert parse_rate("abc") is None and parse_rate("0") is None
    assert kills_for_chance(0.5, 0.5) == 1
    o = drop_odds(1 / 500, 300)
    assert round(o.chance_so_far, 2) == 0.45 and o.expected_total == 500 and o.left_to_typical == 47
    assert kills_to_level(31490, 41) == 769


def test_session_windows_and_kills():
    s = Session()
    t = 10_000.0
    s.add_meso(50, t - 700)       # older than 10 min
    s.add_meso(40, t - 100)
    assert s.window(s.meso_log, 600, t) == 40 and s.window(s.meso_log, 3600, t) == 90
    s.target_exp = 41
    for _ in range(2):
        s.feed_bar(ExpBar(15645, 33.0), t)
    s.feed_bar(ExpBar(15727, 33.2), t + 1)
    assert s.feed_bar(ExpBar(15727, 33.2), t + 2) == 82
    assert s.kills == 2 and s.target_kills == 2


def test_locate_crop_in_frames():
    import cv2
    import numpy as np
    from pathlib import Path
    from mdc.locate import locate
    img = cv2.imread(str(Path(__file__).resolve().parents[1].parent / "samples" / "IMG_0184.png"))
    if img is None:          # sample screenshots only exist on the dev machine
        img = (np.random.default_rng(1).random((900, 1200, 3)) * 255).astype("uint8")
    crop = img[1060:1940, 0:520] if img.shape[0] > 1940 else img[300:600, 100:500]
    noisy = img.copy()
    noisy[0:200] = 0                       # the game moved a bit since the snip
    older = np.roll(img, 40, axis=1)        # an unrelated older frame
    f = locate(crop, [older, noisy])
    exp_y, exp_x = (1060, 0) if img.shape[0] > 1940 else (300, 100)
    assert f and (f.x, f.y) == (exp_x, exp_y) and f.score > 0.9 and f.frame == 1


def test_parse_level():
    assert parsers.parse_level("LV. 41 Wizard (Ice,Lightning)") == 41
    assert parsers.parse_level("Lv.25 BellaSly EXP: 15,712") == 25
    assert parsers.parse_level("HP 760/990") is None


def test_minimap_count_ignores_partial_dot():
    import cv2
    import numpy as np
    from mdc import minimap
    img = np.full((120, 160, 3), 80, np.uint8)
    for i in range(6):                                    # six players in a row
        cv2.circle(img, (15 + i * 20, 40), 3, (0, 0, 230), -1)
    cv2.circle(img, (40, 80), 3, (0, 0, 230), -1)        # one more, half hidden
    img[80:84, 36:45] = 80
    cv2.circle(img, (100, 80), 3, (0, 0, 230), -1)       # two overlapping = one blob
    cv2.circle(img, (104, 80), 3, (0, 0, 230), -1)
    assert minimap.count_players(img) == 8


def test_chat_name_with_misread_colon():
    from mdc.parsers import parse_chat
    ev = parse_chat("KsSS. S>SLOTS 45K EA")
    assert (ev.name, ev.channel) == ("KsSS", "trade")
    assert parse_chat("Hello. how are you").channel == "system"


def test_bidi_keeps_map_name_together():
    from mdc import i18n
    i18n.set_lang("he")
    try:
        assert i18n.bidi("מפה: Free Market <9>").endswith("⁦Free Market <9>⁩")
        assert i18n.bidi("<b>Lv. 30</b>").startswith("‏<b>")
    finally:
        i18n.set_lang("en")


def test_typing_in_chat_box_is_not_a_message():
    from mdc.parsers import parse_chat
    assert parse_chat("Party 9/25 ledger so far").kind == "typing"
    assert parse_chat("[Party] Err500 : 10!").channel == "party"
    assert parse_chat("Partytime : hello").name == "Partytime"


def test_exp_notices_count_kills_without_the_bar():
    from mdc.stats import Session
    s = Session()
    s.target_exp = 52
    for _ in range(3):
        s.add_kill_notice(52, 100.0)
    assert (s.kills, s.target_kills, s.exp_gained) == (3, 3, 156)


def test_minimap_box_follows_the_map_size():
    from pathlib import Path

    import cv2

    from mdc import minimap
    f = cv2.imread(str(Path(__file__).parent / "data" / "minimap_burnt_land.png"))
    x, y, w, h = minimap.find_map_box(f)
    assert h > 140                                     # the whole picture, not a fixed-height slice
    assert minimap.count_players(f[y:y + h, x:x + w]) == 6


def _feed(s, gains, t0=1000.0, step=2.0):
    from mdc.parsers import ExpBar
    exp, t = (s.bar.exp if s.bar else 10_000), t0
    for g in [0] + list(gains):
        exp += g
        for _ in range(2):                     # a change counts once two reads agree
            t += step / 2
            s.feed_bar(ExpBar(exp=exp, pct=exp / 3500), t)
    return s


def test_kills_split_by_map_monsters():
    from mdc.stats import Session, decompose
    assert decompose(253, [43, 60, 75]) is not None and sum(decompose(253, [43, 60, 75]).values()) == 4
    assert dict(decompose(86, [43, 60])) == {43: 2}
    s = Session()
    s.set_map_monsters([(43, 1), (60, 2)])        # Dark Axe Stump, Fire Boar
    s.target_exp, s.target_mob_id = 60, 2
    _feed(s, [60, 43, 86, 103, 120, 60, 163])
    assert s.kills == 1 + 1 + 2 + 2 + 2 + 1 + 3
    assert s.target_kills == 1 + 0 + 0 + 1 + 2 + 1 + 2
    _feed(s, [4090], t0=2000)                      # a quest reward isn't kills
    assert s.kills == 12 and s.exp_gained == 635 + 4090


def test_kills_estimated_in_party():
    from mdc.stats import Session
    s = Session()
    s.set_map_monsters([(43, 1), (60, 2)])
    s.target_exp, s.target_mob_id = 60, 2
    s.in_party = True
    _feed(s, [26, 12, 51, 47, 24, 16, 84])          # shared EXP: 260 = about 4 kills
    assert s.kills == 4 and s.target_kills == 4 and s.kills_estimated


def test_typing_glued_to_mode_button():
    from mdc.parsers import parse_chat
    for t in ("A", "Allwhos tl", "Aiv!", "Aohl"):
        assert parse_chat(t).kind == "typing", t
    assert parse_chat("[Notice] An Administrator will never ask").kind == "chat"


def test_notices_party_and_bonus():
    from mdc.parsers import parse_pickup
    from mdc.stats import Session
    assert parse_pickup("You received EXP (+12)").kind == "exp"
    assert parse_pickup("Bonus ExP for PARTY (+4)").kind == "exp_bonus"
    assert parse_pickup("You have gained mesos (+14)").value == 14
    s = Session()
    s.target_exp = 60
    assert s.add_kill_notice(60, 100.0) == 1 and s.kills == 1          # solo, map unknown: a notice is a kill
    s.add_kill_notice(4, 101.0, bonus=True)                              # party bonus: now in a party
    assert s.party_mode(102.0)
    assert s.add_kill_notice(12, 102.0, own=False) == 0 and s.kills == 1  # yellow: a share of a party kill
    assert not s.party_mode(400.0)                                        # no party bonus for minutes


def test_pickup_rows_over_sand():
    import pathlib

    import cv2
    p = pathlib.Path(__file__).parent / "data" / "pickups_party.png"
    from mdc.ocr import Ocr
    from mdc.parsers import parse_pickup
    evs = [parse_pickup(t) for t in Ocr().read_text_rows(cv2.imread(str(p)))]
    kinds = [e.kind for e in evs if e]
    assert kinds.count("meso") == 2 and "exp" in kinds


def test_own_kill_is_white_party_share_is_yellow():
    import pathlib

    import cv2
    from mdc.ocr import Ocr
    from mdc.parsers import parse_pickup
    p = pathlib.Path(__file__).parent / "data" / "pickups_party2.png"
    got = []
    for t, colour, _y in Ocr().read_text_rows_colored(cv2.imread(str(p))):
        ev = parse_pickup(t)
        if ev and ev.kind == "exp":
            got.append((ev.value, colour))
    assert (12, "yellow") in got and any(c == "white" for _v, c in got)


def test_party_kills_from_white_notices():
    from mdc.stats import Session
    s = Session()
    s.set_map_monsters([(43, 1), (60, 2)])       # Dark Axe Stump, Fire Boar; you get 1/4 of party kills
    s.target_exp, s.target_mob_id = 60, 2
    t = 100.0
    for v, own in [(12, False), (24, True), (8, False), (17, True), (12, False), (24, True), (24, True)]:
        t += 1
        s.add_kill_notice(v, t, own=own)
        s.add_kill_notice(v // 3, t, bonus=True)
    assert s.kills == 4 and s.target_kills == 3
    assert abs(s.party_share() - 0.25) < 0.03


def test_new_rows_counts_repeated_lines():
    from mdc.dedupe import new_rows
    m = "You have gained mesos (+14)"
    a = [("EXP (+12)", 100.0), (m, 120.0)]
    assert new_rows(a, [("EXP (+12)", 80.0), (m, 100.0), (m, 120.0)]) == [2]   # pushed up: one new
    assert new_rows(a, [(m, 120.0)]) == []                                       # top line faded
    assert new_rows(a, [("EXP (+12)", 100.0), (m, 120.0)]) == []                 # nothing new


def test_hidden_number_still_a_kill_in_party():
    from mdc.parsers import parse_pickup
    from mdc.stats import Session
    ev = parse_pickup("You received ExP )")
    assert ev.kind == "exp" and ev.value == 0
    assert parse_pickup("Bonus EXP for PART( (1)") is None or parse_pickup("Bonus EXP for PART( (1)").kind != "exp"
    s = Session()
    s.set_map_monsters([(43, 1), (60, 2)])
    s.target_exp, s.target_mob_id = 60, 2
    s.add_kill_notice(4, 10.0, bonus=True)
    assert s.add_kill_notice(0, 11.0, own=True) == 1 and s.target_kills == 1
    assert s.add_kill_notice(0, 12.0, own=False) == 0


def test_expbar_bracket_misread():
    from mdc.parsers import parse_expbar
    b = parse_expbar("EXP. 46,727113.09%1")
    assert (b.exp, b.pct) == (46727, 13.09)


def test_meowdb_drops_feed_quest_sources(tmp_path, monkeypatch):
    import json

    monkeypatch.setenv("DATACHAT_HOME", str(tmp_path))
    from mdc import drops, gamedata
    gdir = tmp_path / "gamedata"
    gdir.mkdir()
    for name, data in {"monsters.json": [{"id": 50, "name": "Red Drake", "level": 60, "hp": 5184, "exp": 211,
                                          "spawns": [{"map_id": 7, "count": 17}]}],
                       "maps.json": [{"id": 7, "name": "Dangerous Valley II"}],
                       "items.json": [{"id": 4000050, "name": "Dragon Skin", "category": "Etc"}]}.items():
        (gdir / name).write_text(json.dumps(data))
    (gdir / "drops_meowdb.json").write_text(json.dumps({"format": 2, "rates": {"50": [
        {"name": "Dragon Skin", "rate": 0.05}]}, "monsters": {"50": [
        {"item": 4000050, "name": "Dragon Skin", "up": 5, "down": 0, "score": 5},
        {"item": 1, "name": "Fake Hat", "up": 0, "down": 3, "score": -3}]}}))
    monkeypatch.setattr(gamedata, "cache_dir", lambda: gdir)
    monkeypatch.setattr(drops, "cache_dir", lambda: gdir)
    gd = gamedata.GameData()
    dd = drops.DropData(gd)
    assert "Red Drake" in gd.droppers["dragon skin"]
    names = [d.name for d in dd.drops_for(gd.mobs[50])]
    assert "Dragon Skin" in names and "Fake Hat" not in names
    skin = next(d for d in dd.drops_for(gd.mobs[50]) if d.name == "Dragon Skin")
    assert skin.rate == 0.05 and skin.extra["rate_src"] == "osmlib"
    assert [o["map_name"] for o in gd.item_options(gd.items[4000050])] == ["Dangerous Valley II"]


def test_parse_osmlib_table():
    from mdc.drops import parse_osmlib
    html = ('<th>OSMLib rate</th></tr></thead><tbody><tr><td><a href="/msclassic/item-db/296" class="a"><img src="x">'
            '<span class="b">Mokbi Throwing Stars</span></a></td><td class="c"><a href="https://osmlib.com/" '
            'target="_blank">0.01%</a><span>About 1 in 10,000</span></td></tr></tbody>')
    assert parse_osmlib(html) == [{"name": "Mokbi Throwing Stars", "rate": 0.0001}]


def test_expbar_misreads_dont_add_exp():
    from mdc.parsers import ExpBar
    from mdc.stats import Session
    s = Session()
    t = [100.0]

    def feed(exp, pct, n=2):
        g = 0
        for _ in range(n):
            t[0] += 0.7
            g += s.feed_bar(ExpBar(exp, pct), t[0])
        return g
    feed(190000, 52.3)
    assert feed(190066, 52.32) == 66
    assert feed(19006, 52.32) == 0             # a digit lost: rejected, not a rebase
    assert feed(190132, 52.34) == 66           # so the next real reading isn't +171,000
    assert feed(1900132, 52.34) == 0           # a digit doubled
    assert s.exp_gained == 132
    for _ in range(4):                          # the kept reading was the wrong one: recover
        feed(500000, 68.8)
    assert s.bar.exp == 500000 and s.exp_gained == 132


def test_kills_larger_of_bar_and_notices():
    from mdc.stats import Session
    s = Session()
    s.set_map_monsters([(66, 32)])             # Jr. Wraith
    s.target_exp, s.target_mob_id = 66, 32
    _feed(s, [66, 66, 66, 132])                # the bar saw 5 kills
    for i in range(4):                          # the notices only caught 4 (one hidden)
        s.add_kill_notice(66, 1100.0 + i, own=True)
    assert s.kills == 5 and s.target_kills == 5 and s.mob_kills()[32] == 5
    s.target_kills = 0                          # a new grind starts counting from here
    s.add_kill_notice(4, 1200.0, bonus=True)    # party now: the notices count alone
    s.add_kill_notice(22, 1201.0, own=True)
    s.add_kill_notice(9, 1202.0, own=False)
    assert s.target_kills == 1 and s.kills == 6
