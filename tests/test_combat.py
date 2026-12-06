from mdc.combat import Attack, against, level_scale

HOG = {"name": "Iron Hog", "level": 28, "hp": 572, "stats": {"PDDamage": 500, "MDDamage": 100},
       "elements": {"Lightning": "Weak"}}


def test_magic_vs_iron_hog():
    a = Attack(lo=200, hi=300, skill_pct=100, element="Lightning", level=41, crit_rate=0)
    r = against(a, HOG)
    assert (r.lo, r.hi) == (125, 187)           # ×100/200 defense ×1.25 weak
    assert r.hits_best == 3 and r.hits_worst == 5
    assert 3 <= r.hits_typical <= 5


def test_physical_uses_physical_defense():
    a = Attack(lo=600, hi=600, magic=False, level=41, crit_rate=0)
    r = against(a, HOG)
    assert r.lo == 100                          # ×100/600


def test_level_gap_lowers_damage():
    assert level_scale(30, 40) == 1.0
    assert abs(level_scale(45, 40) - 1 / 1.125) < 1e-9


def test_lines_per_cast():
    a = Attack(lo=100, hi=100, lines=2, level=41, crit_rate=0)
    r = against(a, HOG)
    assert r.hits_typical == 12 and r.casts_typical == 6


def test_spell_from_magic_and_int():
    # Cold Beam-like spell: 164% on MAGIC 177, INT 189, mastery 60%
    a = Attack(skill_pct=164, magic_total=177, int_total=189, mastery=0.6, element="Ice", level=41, crit_rate=0)
    r = against(a, HOG)                         # Ice is neutral on Iron Hog, magic DEF 100 halves it
    assert (r.lo, r.hi) == (276, 364)
    assert r.hits_best == 2 and r.hits_worst == 3


def test_reads_stat_and_skill_windows():
    from pathlib import Path

    import cv2

    from mdc.charwin import parse_skills, parse_stats
    st = parse_stats(['CHARACTER STAT', 'HAME Err500', 'JOB MAGICIAN', 'WIZARD-ICE/LIGHTNING ATTACK 40-53',
                      'LEVEL 41 WEAPON DEF. 151', 'HP 382/990 MAGIC 177 (+10)', 'MP 320/1868 MAGIC DEF. 191',
                      'STR 4 CRIT. RATE 7%', 'DEH 4 CRIT. DAMAGE 121%', 'IHT 189 (180+9) SPEED 100%'])
    assert (st.level, st.int_, st.magic, st.attack_lo, st.attack_hi, st.crit_rate, st.crit_dmg, st.job) == \
        (41, 189, 177, 40, 53, 7, 121, "I/L Wizard")
    sk = parse_skills(['SKILL INVENTORY', 'Ice & Lightning Basics', 'MP Eater', '0', 'Cold Beam', '27',
                       'Thunder Bolt', '6', 'SKILL POINT 0'])
    assert sk == {"MP Eater": 0, "Cold Beam": 27, "Thunder Bolt": 6}


def test_finds_both_windows_by_title():
    from pathlib import Path

    import cv2

    from mdc.charwin import WindowReader
    f = cv2.imread(str(Path(__file__).parent / "data" / "stat_skill_frame.png"))
    assert set(WindowReader().find(f)) == {"stat", "skill"}


def test_monster_vs_you():
    from mdc.combat import acc_for_sure_hit, hit_chance, touch_damage
    lo, hi = touch_damage({"stats": {"PADamage": 136}}, weapon_def=151, level=41)
    assert 0 < lo < hi < 136 * 1.4
    mob = {"level": 28, "stats": {"eva": 17}}
    need = acc_for_sure_hit(mob, 41)
    assert hit_chance(need, mob, 41) == 1.0 and hit_chance(max(0, need - 1), mob, 41) < 1.0


def test_verdict_from_stat_window():
    from mdc.myfight import verdict

    class GD:
        skills = {}
    c = {"char": {"level": 42, "int": 194, "magic": 180, "accuracy": 89, "weapon_def": 151, "hp_max": 1006}}
    easy = verdict(GD(), c, {"level": 19, "hp": 350, "stats": {"PADamage": 40, "MDDamage": 10, "eva": 5}}, 42)
    hard = verdict(GD(), c, {"level": 60, "hp": 5184, "stats": {"PADamage": 306, "MDDamage": 15, "eva": 35}}, 42)
    assert easy.rating == "easy" and hard.rating == "no" and hard.acc_need > 89
    assert verdict(GD(), {}, {"level": 1, "hp": 10}) is None
