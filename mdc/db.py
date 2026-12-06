"""SQLite log: chat, pickups and minimap samples per map + channel."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat(ts REAL, channel TEXT, name TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS events(ts REAL, kind TEXT, value INTEGER, text TEXT, map TEXT);
CREATE TABLE IF NOT EXISTS crowd(ts REAL, map TEXT, channel INTEGER, players INTEGER);
CREATE INDEX IF NOT EXISTS crowd_map ON crowd(map, channel, ts);
CREATE TABLE IF NOT EXISTS seen_drops(ts REAL, mob_id INTEGER, item TEXT);
CREATE TABLE IF NOT EXISTS mob_kills(mob_id INTEGER PRIMARY KEY, kills INTEGER);
CREATE TABLE IF NOT EXISTS grinds(started REAL, ended REAL, mob_id INTEGER, item TEXT, kills INTEGER, got INTEGER);
"""


class Db:
    def __init__(self, path: Path) -> None:
        # Written by the worker thread, read by the UI thread: one lock for both.
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.executescript(SCHEMA)
        self.lock = threading.Lock()

    def _exec(self, q: str, args: tuple):
        with self.lock:
            return self.con.execute(q, args).fetchall()

    def chat(self, channel: str, name: str, text: str) -> None:
        self._exec("INSERT INTO chat VALUES(?,?,?,?)", (time.time(), channel, name, text))

    def event(self, kind: str, value: int, text: str, map_name: str) -> None:
        self._exec("INSERT INTO events VALUES(?,?,?,?,?)", (time.time(), kind, value, text, map_name))

    def crowd(self, map_name: str, channel: int, players: int) -> None:
        self._exec("INSERT INTO crowd VALUES(?,?,?,?)", (time.time(), map_name, channel, players))

    def crowd_rows(self, map_name: str, since_s: float = 7 * 86400) -> list[tuple[int, float, int, float]]:
        """Per channel: last seen players, when, and the average for this hour of day."""
        cutoff = time.time() - since_s
        hour = time.localtime().tm_hour
        q = """
        SELECT channel,
               (SELECT players FROM crowd c2 WHERE c2.map=c.map AND c2.channel=c.channel ORDER BY ts DESC LIMIT 1),
               MAX(ts),
               AVG(CASE WHEN CAST(strftime('%H', ts, 'unixepoch', 'localtime') AS INTEGER)=? THEN players END)
        FROM crowd c WHERE map=? AND ts>=? GROUP BY channel"""
        return [(int(ch), int(last), float(ts), avg) for ch, last, ts, avg in
                self._exec(q, (hour, map_name, cutoff))]

    def seen_drop(self, mob_id: int, item: str) -> None:
        self._exec("INSERT INTO seen_drops VALUES(?,?,?)", (time.time(), mob_id, item))

    def add_kills(self, mob_id: int, n: int) -> None:
        self._exec("INSERT INTO mob_kills VALUES(?,?) ON CONFLICT(mob_id) DO UPDATE SET kills = kills + ?",
                   (mob_id, n, n))

    def mine(self, mob_id: int) -> tuple[dict[str, int], int]:
        """Your own drops and kills for one monster (all sessions)."""
        drops = dict(self._exec("SELECT item, COUNT(*) FROM seen_drops WHERE mob_id=? GROUP BY item", (mob_id,)))
        k = self._exec("SELECT kills FROM mob_kills WHERE mob_id=?", (mob_id,))
        return drops, (k[0][0] if k else 0)

    def grind_log(self, started: float, mob_id: int, item: str, kills: int, got: bool) -> None:
        self._exec("INSERT INTO grinds VALUES(?,?,?,?,?,?)", (started, time.time(), mob_id, item, kills, int(got)))
        self.commit()

    def grind_history(self, item: str) -> list[tuple]:
        return self._exec("SELECT kills, got, ended FROM grinds WHERE item=? ORDER BY ended DESC LIMIT 10", (item,))

    def commit(self) -> None:
        with self.lock:
            self.con.commit()
