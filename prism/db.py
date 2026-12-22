"""Append-only market vintages and first-seen social features. All times normalized to Beijing."""

import hashlib
import hmac
import json
import math
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from .settings import HOME, instant, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS obs(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL, series TEXT NOT NULL, day TEXT NOT NULL,
  value REAL NOT NULL, source TEXT NOT NULL, url TEXT NOT NULL,
  available TEXT NOT NULL, seen TEXT NOT NULL,
  UNIQUE(code, series, day, source, available)
);
CREATE INDEX IF NOT EXISTS series_keys ON obs(code,series,day,id);
CREATE TABLE IF NOT EXISTS posts(
  platform TEXT NOT NULL, pid TEXT NOT NULL, published TEXT NOT NULL, available TEXT NOT NULL,
  author TEXT NOT NULL, source TEXT NOT NULL, url TEXT NOT NULL, scope TEXT NOT NULL,
  sampling TEXT NOT NULL, features TEXT NOT NULL, seen TEXT NOT NULL,
  PRIMARY KEY(platform,pid)
);
CREATE TABLE IF NOT EXISTS statements(
  oid TEXT PRIMARY KEY, published TEXT NOT NULL, source TEXT NOT NULL,
  available TEXT NOT NULL, body TEXT NOT NULL, seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, started TEXT NOT NULL, finished TEXT,
  n INTEGER NOT NULL DEFAULT 0, inserted INTEGER NOT NULL DEFAULT 0, warnings TEXT DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'running'
);
CREATE TABLE IF NOT EXISTS fetches(
  job INTEGER, source TEXT, last_success TEXT, n INTEGER, UNIQUE(job,source)
);
CREATE TABLE IF NOT EXISTS snapshots(
  code TEXT NOT NULL, stamp TEXT NOT NULL, asof TEXT NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY(code,stamp)
);
"""


def dumps(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Store:
    def __init__(self, home=HOME):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home / "prism.sqlite"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
        salt = self.home / "anonymize.salt"
        if not salt.exists():
            try:
                with salt.open("xb") as out:
                    out.write(secrets.token_bytes(32))
            except FileExistsError:
                pass
        self.salt = salt.read_bytes()
        if len(self.salt) != 32:
            raise ValueError("本地匿名标记密盐损坏")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def query(self, sql, args=()):
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def stamp(self, platform, key):
        return hmac.new(self.salt, f"{platform}/{key}".encode(), hashlib.sha256).hexdigest()

    def begin(self, name):
        with self.connect() as db:
            return db.execute(
                "INSERT INTO jobs(name,started) VALUES (?,?)", (name, now().isoformat())
            ).lastrowid

    def finish(self, job, n, inserted, warnings):
        status = ("partial" if n else "failed") if warnings else "ok"
        with self.connect() as db:
            db.execute(
                "UPDATE jobs SET finished=?,n=?,inserted=?,warnings=?,status=? WHERE id=?",
                (now().isoformat(), n, inserted, dumps(warnings), status, job),
            )

    def save(self, kind, rows, job=None):
        if not rows:
            return 0
        if kind == "social":
            from .sentiment import classify
        stamp, sources, removed = now().isoformat(), {}, 0
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            opinion_links = {}
            if kind == "opinions":
                for existing in db.execute("SELECT body FROM statements"):
                    item = json.loads(existing[0])
                    for url in [item["url"], *item.get("related_urls", "").split("|")]:
                        if url:
                            opinion_links[url] = item
            for row in rows:
                src = row["source"]
                sources[src] = sources.get(src, 0) + 1
                available = instant(row["available_at"])
                if kind == "quotes":
                    day = date.fromisoformat(row["date"]).isoformat()
                    value = float(row["value"])
                    if not math.isfinite(value) or day > stamp[:10] or available[:10] < day:
                        raise ValueError("行情数值或可见时间不合法")
                    code, key = row["code"], row["series"]
                    prev = db.execute(
                        """SELECT value FROM obs WHERE code=? AND series=? AND day=?
                                         AND source=? ORDER BY id DESC LIMIT 1""",
                        (code, key, day, src),
                    ).fetchone()
                    if prev and math.isclose(value, prev[0], rel_tol=1e-10):
                        continue
                    # Keep revisions, never substitute a later correction into an earlier signal.
                    if prev:
                        available = max(available, stamp)
                    db.execute(
                        """INSERT OR IGNORE INTO obs(code,series,day,value,source,url,
                                  available,seen) VALUES (?,?,?,?,?,?,?,?)""",
                        (code, key, day, value, src, row["url"], available, stamp),
                    )
                elif kind == "social":
                    p = row["platform"]
                    pid = self.stamp(p, row["post_id"])
                    if db.execute(
                        "SELECT 1 FROM posts WHERE platform=? AND pid=?", (p, pid)
                    ).fetchone():
                        continue
                    features = classify(row["text"])
                    features["digest"] = self.stamp(p, "content/" + features["digest"])
                    db.execute(
                        "INSERT INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            p,
                            pid,
                            instant(row["published_at"]),
                            available,
                            self.stamp(p, row["author_id"]) if row["author_id"] else "",
                            src,
                            row["url"],
                            row["scope"],
                            row["sampling"],
                            dumps(features),
                            stamp,
                        ),
                    )
                elif kind == "opinions":
                    links = [row["url"], *filter(None, row.get("related_urls", "").split("|"))]
                    existing = [opinion_links[u] for u in links if u in opinion_links]
                    if existing and (
                        not row.get("verified") or any(o.get("verified") for o in existing)
                    ):
                        continue
                    # Only unscored discovery records may be upgraded upon review.
                    for item in existing:
                        removed += db.execute(
                            "DELETE FROM statements WHERE oid=?", (item["id"],)
                        ).rowcount
                    if db.execute("SELECT 1 FROM statements WHERE oid=?", (row["id"],)).fetchone():
                        raise ValueError("发言事件标识与另一出处冲突")
                    db.execute(
                        "INSERT OR IGNORE INTO statements VALUES (?,?,?,?,?,?)",
                        (row["id"], instant(row["published_at"]), src, available, dumps(row), stamp),
                    )
                    opinion_links.update(dict.fromkeys(links, row))
                else:
                    raise ValueError("未知数据类型")
            added = db.total_changes - removed
            if job is not None:
                db.executemany(
                    """INSERT INTO fetches(job,source,last_success,n) VALUES(?,?,?,?)
                                  ON CONFLICT(job,source) DO UPDATE SET n=n+excluded.n,
                                  last_success=excluded.last_success""",
                    ((job, key, stamp, count) for key, count in sources.items()),
                )
        return added

    def observations(self, code, cutoff):
        return self.query(
            """SELECT code,series,day,value,available,source,url,seen FROM obs
                             WHERE id IN (
                               SELECT min(id) FROM obs WHERE code IN (?,'ALL') AND available<=?
                               GROUP BY code,series,day,source) ORDER BY day,id""",
            (code, cutoff),
        )

    def posts(self, cutoff):
        result = self.query(
            """SELECT platform,pid AS post_id,author AS author_id,published AS published_at,
                                available AS available_at,source,url,scope,sampling,features
                                FROM posts WHERE available<=? ORDER BY available,published,pid""",
            (cutoff,),
        )
        for row in result:
            row["features"] = json.loads(row["features"])
        return result

    def opinions(self, cutoff):
        return [
            json.loads(row["body"])
            for row in self.query(
                "SELECT body FROM statements WHERE available<=? ORDER BY published DESC", (cutoff,)
            )
        ]

    def stats(self):
        rows = self.query("""
          WITH points AS (
            SELECT source,day FROM obs UNION ALL
            SELECT source,substr(published,1,10) FROM statements UNION ALL
            SELECT source,substr(published,1,10) FROM posts
          )
          SELECT source,count(*) AS n,min(day) AS start,max(day) AS end,
            (SELECT max(last_success) FROM fetches f WHERE f.source=points.source) AS last_success
          FROM points GROUP BY source""")
        return {r["source"]: r for r in rows}

    def jobs(self, limit=10):
        rows = self.query("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))
        for row in rows:
            row["warnings"] = json.loads(row["warnings"])
        return rows

    def snapshot(self, code, asof, values):
        with self.connect() as db:
            db.execute(
                """INSERT INTO snapshots VALUES(?,?,?,?)
                         ON CONFLICT(code,stamp) DO UPDATE SET asof=excluded.asof,data=excluded.data""",
                (code, now().isoformat(), asof, dumps(values)),
            )
