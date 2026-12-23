"""Cloud-only collection, sanity checks and atomic publication for the public site."""

import gzip
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
import zipfile
from datetime import time as clock
from datetime import timedelta
from pathlib import Path

import requests

from prism.settings import HOME, now, settings
from prism.sources import valuation

SITE = "https://facet-ashare.zhangxiaoye042.chatgpt.site"
STATE = {"prism.sqlite", "anonymize.salt"}
CODES = ("000300", "000905", "000852", "000001")


def permitted(name):
    return name in STATE or re.fullmatch(r"szse-calendar/\d{4}-\d\d\.json", name)


def archive(home):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(STATE):
            z.write(home / name, name)
        for path in (home / "szse-calendar").glob("*.json"):
            name = path.relative_to(home).as_posix()
            if permitted(name):
                z.write(path, name)
    return out.getvalue()


def restore(home, data):
    home.mkdir(parents=True, exist_ok=True)
    if any(home.iterdir()):
        raise ValueError("Need a clean temporary cloud workspace")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if (
            len(names) != len(set(names))
            or not STATE.issubset(names)
            or not all(map(permitted, names))
            or sum(f.file_size for f in z.infolist()) > 180_000_000
            or z.getinfo("anonymize.salt").file_size != 32
        ):
            raise ValueError("Invalid checkpoint")
        for name in names:
            path = home / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(z.read(name))
    db = sqlite3.connect(home / "prism.sqlite")
    try:
        if db.execute("pragma quick_check").fetchone()[0] != "ok":
            raise ValueError("Invalid database")
    finally:
        db.close()


def request(path, key=None, body=None):
    headers = {"Cache-Control": "no-cache"}
    if key:
        headers.update({"X-Facet-Key": key, "Content-Type": "application/octet-stream"})
    for delay in (0, 3, 10):
        time.sleep(delay)
        try:
            res = requests.request(
                "PUT" if body is not None else "GET",
                SITE + path,
                headers=headers,
                data=body,
                timeout=(10, 90),
                allow_redirects=False,
            )
        except (requests.Timeout, requests.ConnectionError):
            if delay == 10:
                raise
            continue
        if res.status_code == 409 and path.startswith("/api/checkpoint/") and body:
            return b""  # The caller checks the complete object by readback.
        if 200 <= res.status_code < 300:
            return res.content
        if res.status_code < 500 and res.status_code != 429:
            break
    raise RuntimeError(f"{path} HTTP {res.status_code}")


def expected(at, days):
    end = at.date() - timedelta(days=int(at.time() < clock(15, 15)))
    if end > days[-1] and (end.year, end.month) != (days[-1].year, days[-1].month):
        raise ValueError("Exchange calendar not yet confirmed")
    return max(d for d in days if d <= end).isoformat()


def validate(feed, asof):
    def read(name):
        return json.loads(gzip.decompress((feed / (name + ".bin")).read_bytes()))

    meta = read("meta")
    if set(meta["config"]["indices"]) != set(CODES) or len(read("compare")) != 4:
        raise ValueError("Unexpected coverage")
    job = read("sources")["jobs"][0]
    if job["status"] not in ("ok", "partial") or not job["n"]:
        raise ValueError("No fresh collection")
    scores = set()
    if "frenzy" not in meta["signals"]:
        raise ValueError("Missing retail proxy")
    for code in CODES:
        desk = read(code + "-desk")
        chart = read(code + "-charts")
        n = len(chart["date"])
        if (
            desk["code"] != code
            or desk["gaps"]
            or desk["asof"] != asof
            or chart["date"][-1] != asof
            or n < 1000
            or not 0 < chart["close"][-1] == desk["latest"]["close"]
            or not 0 <= desk["latest"]["fear"] <= 100
        ):
            raise ValueError(
                f"Stale or incomplete market data for {code}, expected {asof}"
            )
        retail = desk["frenzy"]
        detail, report = retail["detail"], retail["summary"]
        score = chart["frenzy"][-1]
        scores.add(score)
        ranks = [c["rank"] for c in detail["components"]]
        if (
            len(ranks) != 3
            or detail["date"] != asof
            or detail["score"] != score
            or desk["latest"]["frenzy"] != score
            or (score is None) != (None in ranks)
            or (
                score is not None
                and (not 0 <= score <= 100 or abs(sum(ranks) / 3 - score) > 0.000002)
            )
            or report["n_scores"] != desk["counts"]["frenzy"]
            or not report["n_scores"]
            or report["end"] != asof
            or report["horizons"] != [5, 20, 60]
        ):
            raise ValueError("Invalid retail proxy for " + code)
        paths = read(code + "-paths")
        bottom = read(code + "-bottom")
        current = bottom["latest"]["frenzy"]
        if (
            bottom["asof"] != asof
            or (current is None) != (score is None)
            or (score is not None and abs(current - score) > 1e-6)
            or len(bottom["rows"]) != 54
            or len(bottom["grid"]["rows"]) != 81
            or len(bottom["grid"]["latest"]) != 9
            or bottom["grid"]["recovery"] != 20
        ):
            raise ValueError("Stale or incomplete bottom study for " + code)
        for h in (5, 20, 60):
            if len(paths[str(h)]) != n or any(
                x is not None for x in paths[str(h)][-h:]
            ):
                raise ValueError("Invalid forward window")
            read(f"{code}-ask-{h}")
            for sp in (0.6, 0.7, 0.8):
                read(f"{code}-reg-{h}-{sp}")
        for suffix in ("audit", "curve", "opinions", "social"):
            read(code + "-" + suffix)
        for signal in {s if desk["counts"][s] else "empty" for s in meta["signals"]}:
            grid = read(code + "-grid-" + signal)
            if signal != "empty" and len(grid["score"]) != n:
                raise ValueError("Invalid series")
            for sp in (0.6, 0.7, 0.8):
                for t in (80,) if signal == "empty" else (70, 75, 80, 85, 90):
                    test = grid[f"{sp}-{t}"]
                    if (
                        test["horizons"] != [5, 20, 60]
                        or test["n_days"]
                        != (report["n_days"] if signal == "frenzy" else n)
                        or not test["rows"]
                    ):
                        raise ValueError("Incomplete backtest")
    if len(scores) != 1:
        raise ValueError("Retail proxy should be the same across all benchmarks")
    return meta["now"], job["status"] == "partial" or None in scores


def pack(feed, **meta):
    files = {f.name: f.read_bytes() for f in sorted(feed.glob("*.bin"))}
    entries = {name: len(data) for name, data in files.items()}
    header = json.dumps(dict(meta, entries=entries), separators=(",", ":")).encode()
    return len(header).to_bytes(4, "big") + header + b"".join(files.values())


def main():
    if not os.getenv("PRISM_HOME") or set(settings()["indices"]) != set(CODES):
        raise ValueError("Missing isolated cloud settings")
    key = os.environ.pop("FACET_PUBLISH_KEY")
    if not re.fullmatch(r"[\w-]{64}", key, re.ASCII):
        raise ValueError("Publisher credential not configured")
    head = json.loads(request("/feed/current.json"))
    cron = os.getenv("FACET_CRON")
    start = now()
    if (
        cron
        and head.get("scheduled")
        and head["generated"][:10] == start.date().isoformat()
        and not head.get("partial")
    ):
        print("Already published today")
        return
    parent = head["id"]
    if not re.fullmatch(r"seed|\d{14}-[a-f0-9]{12}", parent):
        raise ValueError("Unknown revision")
    restore(HOME, request("/api/checkpoint/" + parent, key))
    subprocess.run([sys.executable, "-m", "prism", "update"], check=True)
    asof = expected(start, valuation._sessions())
    if asof < head["asof"]:
        raise ValueError("Market date regression")
    subprocess.run([sys.executable, "-m", "cloud.export_public"], check=True)
    feed = HOME / "output" / "feed"
    generated, partial = validate(feed, asof)
    verifier = Path(__file__).parent / "site" / "tools" / "check.mjs"
    subprocess.run(["node", str(verifier), str(feed)], check=True)
    revision = now().strftime("%Y%m%d%H%M%S-") + secrets.token_hex(6)
    state = archive(HOME)
    path = "/api/checkpoint/" + revision
    request(path, key, state)
    if hashlib.sha256(request(path, key)).digest() != hashlib.sha256(state).digest():
        raise ValueError("Checkpoint readback failed")
    body = pack(
        feed,
        previous=parent,
        generated=generated,
        asof=asof,
        partial=partial,
        scheduled=bool(cron),
    )
    request("/api/release/" + revision, key, body)
    if json.loads(request("/feed/current.json"))["id"] != revision:
        raise ValueError("Release not visible")
    for name in ["meta", "sources", *[c + s for c in CODES for s in ("-desk", "-bottom")]]:
        public = request(f"/feed/{revision}/{name}.bin")
        if public != (feed / (name + ".bin")).read_bytes():
            raise ValueError("Public readback mismatch for " + name)
    print("Published and verified", revision, "market date", asof, "partial", partial)


if __name__ == "__main__":
    main()
