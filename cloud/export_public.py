"""Build derived public reports from a dedicated Facet data directory, never from a personal workspace."""

import gzip
import json
import os
import re
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from prism import ai, validation
from prism.db import Store
from prism.factors import PLATFORMS, SIGNALS, UNITS
from prism.research import Book
from prism.settings import now, settings
from prism.update import registry

if not os.environ.get("PRISM_HOME"):
    raise RuntimeError("Set PRISM_HOME to a dedicated, public-only export database")
OUT = Path(os.environ["PRISM_HOME"]) / "output" / "feed"
OUT.mkdir(parents=True, exist_ok=True)
CODES = settings()["indices"]
ALLOWED = {
    "sina_finance_li",
    "sina_li",
    "sina_live_li",
    "csindex",
    "csi_daily",
    "chinabond",
    "cboe",
    "sse_margin",
    "pb_archive",
    "v2ex",
}


def scrub(data):
    if isinstance(data, dict):
        return {
            k: scrub(v)
            for k, v in data.items()
            if k
            not in (
                "evidence",
                "author",
                "pid",
                "oid",
                "annotation",
                "body",
                "text",
                "token",
                "author_hash",
            )
        }
    if isinstance(data, (tuple, list)):
        return [scrub(v) for v in data]
    return data


def save(name, data):
    buf = json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    if re.search(
        rb"(?i)(sk-[a-z0-9_-]{18,}|ghp_[a-z0-9]{20,}|github_pat_|:\\\\Users\\\\|PRISM_AI_KEY|anonymize\.salt|\.sqlite|\"author\"|\"pid\"|\"evidence\"|\"body\")",
        buf,
    ):
        raise ValueError("Unexpected private field " + name)
    (OUT / (name + ".bin")).write_bytes(gzip.compress(buf, compresslevel=5, mtime=0))


def matrix(rows):
    if not rows:
        return []
    keys = list(rows[0])
    return [keys, *[[r.get(k) for k in keys] for r in rows]]


def public_one(args):
    code, stamp = args
    b = Book(Store(), code, settings(), stamp)
    if b.missing_days or not b.days:
        raise ValueError("Incomplete market history for " + code)
    save(code + "-desk", scrub(b.dashboard()))
    save(code + "-bottom", b.bottom_report)
    save(code + "-opinions", scrub(dict(items=b.opinions, summary=b.opinion_summary)))
    save(code + "-social", scrub(dict(items=b.social, summary=b.summary)))
    hist = b.history(
        0,
        [
            "close",
            "fear",
            "frenzy",
            "frenzy_margin",
            "frenzy_share",
            "frenzy_spread",
            "frenzy_margin_rank",
            "frenzy_share_rank",
            "frenzy_spread_rank",
            "price_core",
            "vix",
            "turnover",
            "breadth",
            "pe",
            "pb",
            "pe_rank",
            "pb_rank",
            "yield_gap",
            "yield_gap_rank",
            "bond10",
            "temperature",
            "broad",
            "view",
            "review",
        ],
    )
    save(code + "-charts", hist)
    save(code + "-curve", {"date": hist["date"], "close": hist["close"]})
    # Daily audit uses the source dates, rank counts and model results. No raw posts or local files.
    audit = {}
    refs = []

    def reference(r):
        v = [r.get(k) for k in ("source", "url", "bond_url", "seen")]
        if v not in refs:
            refs.append(v)
        return refs.index(v)

    for key, byday in b.prov.items():
        if key not in (
            "pe",
            "pb",
            "bond10",
            "yield_gap",
            "vix",
            "close",
            "turnover",
            "breadth",
        ):
            continue
        audit[key] = [
            [reference(r), r["day"], r["available"]] if (r := byday.get(day)) else None
            for day in b.days
        ]
    ranks = {}
    for k in (
        "pe",
        "pb",
        "yield_gap",
        "momentum",
        "volatility",
        "relative_volume",
        "turnover",
        "margin",
        "breadth",
        "vix",
    ):
        win = b.cfg["valuation_days" if k in ("pe", "pb", "yield_gap") else "rank_days"]
        vals = b.full[k].to_numpy(dtype=float)
        entries = []
        for i, x in enumerate(vals):
            if np.isnan(x):
                entries.append(None)
                continue
            prev = vals[max(0, i - win) : i]
            entries.append(
                [
                    round(x, 8),
                    int((prev < x).sum()),
                    int((prev == x).sum()),
                    int(np.isfinite(prev).sum()),
                ]
            )
        ranks[k] = entries
    save(code + "-audit", dict(refs=refs, inputs=audit, ranks=ranks))
    price = b.frame.close.to_numpy(float)
    paths = {
        h: [
            [round(x, 9) for x in p] if np.isfinite(p).all() else None
            for p in validation._outcomes(price, h)
        ]
        for h in (5, 20, 60)
    }
    save(code + "-paths", paths)
    splits = (0.6, 0.7, 0.8)
    for sp in splits:
        for h in (5, 20, 60):
            save(f"{code}-reg-{h}-{sp}", b.independent(h, split=sp))
    empty_done = False
    for key in SIGNALS:
        empty = not b.counts[key]
        if empty and empty_done:
            continue
        out = {}
        for sp in splits:
            for level in (80,) if empty else (70, 75, 80, 85, 90):
                result = b.test(key, level, sp)
                result.pop("events")
                for field in ("rows", "sensitivity"):
                    result[field] = matrix(result[field])
                out[f"{sp}-{level}"] = result
        out["score"] = (
            []
            if empty
            else [
                float(v) if np.isfinite(v) else None
                for v in b.frame[key].to_numpy(float)
            ]
        )
        save(code + "-grid-" + ("empty" if empty else key), out)
        empty_done |= empty
    # Generate all supported statistical answers using the original methods, with no external model.
    b.independent = lru_cache(16)(b.independent)
    b.test = lru_cache(120)(b.test)
    for h in (5, 20, 60):
        answers = {}
        for key in [*SIGNALS, "all", "full", "single"]:
            for more in (False, True):
                q = {
                    "all": "哪些指标有独立预测能力",
                    "full": "满仓",
                    "single": "小红书梭哈",
                }.get(key, "独立预测能力" if more else "样本表现")
                selected, n, proof = ai.context(b, q, key, h)
                if key in SIGNALS and selected != key:
                    raise ValueError(key)
                answers[key + ("+" if more else "")] = dict(
                    local=ai.local_interpretation(selected, n, proof),
                    answer=None,
                    signal=selected,
                    horizon=n,
                    proof=proof,
                )
        save(f"{code}-ask-{h}", answers)
    print(code, b.asof, "days", len(b.days), "fear", b.latest.get("fear"), flush=True)
    return scrub(b.compact())


def main():
    db = Store()
    cfg = settings()
    stats = db.stats()
    if (
        set(stats) - ALLOWED
        or db.query("SELECT 1 FROM jobs WHERE name LIKE 'CSV%' OR finished IS NULL")
        or db.query("SELECT 1 FROM posts WHERE platform!='v2ex'")
    ):
        raise ValueError("Refusing to publish mixed, imported or non-public data")
    stamp = now().isoformat()
    with ProcessPoolExecutor(max_workers=2) as pool:
        compact = list(pool.map(public_one, [(code, stamp) for code in CODES]))
    save("compare", compact)
    cfg["update_enabled"] = False
    save(
        "meta",
        dict(
            config=cfg,
            signals=SIGNALS,
            units=UNITS,
            platforms=PLATFORMS,
            now=stamp,
            ai={"configured": False, "provider": "DeepSeek"},
            version="1.0-public",
        ),
    )
    jobs = [
        {
            k: r[k]
            for k in (
                "id",
                "started",
                "finished",
                "status",
                "n",
                "inserted",
                "warnings",
            )
        }
        | {"name": "公开数据采集"}
        for r in db.jobs(4)
    ]
    save(
        "sources",
        dict(
            items=[dict(x, stats=stats.get(x["id"])) for x in registry()],
            jobs=jobs,
            snapshots=[],
        ),
    )
    print(
        "Complete", stamp, sum(x.stat().st_size for x in OUT.glob("*.bin")), flush=True
    )


if __name__ == "__main__":
    main()
