"""Reprice each exported group with the standard library and first recorded CSI closes.

No calls to the production backtest or factor code. History supplies only trading dates
and signals, so this checks forward outcomes, not the upstream historical availability.
"""

import argparse
import csv
import json
import math
import os
import sqlite3
from http.client import HTTPConnection
from itertools import pairwise
from pathlib import Path
from statistics import fmean, median, stdev

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.getenv("PRISM_HOME", str(ROOT / ".runtime"))).expanduser()


def fetch(port, route):
    client = HTTPConnection("127.0.0.1", port, timeout=40)
    try:
        client.request("GET", "/api/" + route)
        response = client.getresponse()
        if response.status != 200:
            raise ValueError(f"{route} HTTP {response.status}")
        return json.loads(response.read())
    finally:
        client.close()


def reprice(closes):
    peak = closes[0]
    worst = 0.0
    for price in closes:
        peak = max(peak, price)
        worst = min(worst, (price - peak) / peak)
    vol = stdev(math.log(b / a) for a, b in pairwise(closes))
    return 100 * (closes[-1] - closes[0]) / closes[0], 100 * worst, 100 * math.sqrt(252) * vol


def compare(row, key, value):
    actual = row[key]
    if value is None and actual == "":
        return
    if value is not None and actual and math.isclose(float(actual), value, abs_tol=1e-8, rel_tol=1e-12):
        return
    desc = [row[k] for k in ("代码", "signal", "horizon", "group")]
    raise ValueError(f"{desc} {key} 报表 {actual}，独立复算 {value}")


def audit_group(row, history, paths):
    h = int(row["horizon"])
    threshold = float(row["threshold"])
    scores = history[row["signal"]]
    pool = [i for i in paths if scores[i] is not None and 0 <= scores[i] <= 100]
    indices = {
        "eligible": pool,
        "high": [i for i in pool if scores[i] >= threshold],
        "low": [i for i in pool if scores[i] <= 100 - threshold],
    }[row["group"]]
    separate = []
    for i in indices:
        if not separate or i >= separate[-1] + h:
            separate.append(i)
    compare(row, "n", len(indices))
    compare(row, "n_nonoverlap", len(separate))
    keys = (
        "mean_return",
        "median_return",
        "mean_drawdown",
        "mean_volatility",
        "win_rate",
        "nonoverlap_return",
        "excess_return",
        "overlap_pct",
    )
    if not indices:
        for key in keys:
            compare(row, key, None)
        return 0
    gains, losses, vola = zip(*(paths[i] for i in indices))
    mean = fmean(gains)
    stats = (
        mean,
        median(gains),
        fmean(losses),
        fmean(vola),
        100 * sum(r > 0 for r in gains) / len(gains),
        fmean(paths[i][0] for i in separate),
        mean - fmean(paths[i][0] for i in pool),
        100 * (1 - len(separate) / len(indices)),
    )
    for key, value in zip(keys, stats, strict=True):
        compare(row, key, value)
    return 1


def audit(db, report, port):
    with report.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("请先生成报告")
    meta = fetch(port, "meta")
    signals = set(meta["signals"])
    codes = sorted({row["代码"] for row in rows})
    found = {(r["代码"], r["signal"], int(r["horizon"]), r["group"]) for r in rows}
    expected = {
        (c, s, h, g)
        for c in codes
        for s in signals
        for h in (5, 20, 60)
        for g in ("high", "low", "eligible")
    }
    if not set(codes) <= set(meta["config"]["indices"]) or len(found) != len(rows) or found != expected:
        raise ValueError("组合不完整、代码不匹配或发现重复行")
    nonempty = total = 0
    for code in codes:
        history = fetch(port, f"history?length=0&code={code}")
        dates = history["date"]
        prices = dict(
            db.execute(
                """SELECT day,value FROM obs WHERE id IN (
                   SELECT min(id) FROM obs WHERE series='close' AND code=? AND source='csindex'
                   GROUP BY day)""",
                (code,),
            )
        )
        if not dates or sorted(set(dates)) != dates or any(prices.get(d, 0) <= 0 for d in dates):
            raise ValueError(f"缺少行情或日期异常 {code}")
        close = [prices[d] for d in dates]
        if close != history["close"]:
            raise ValueError(f"当前库与 API 收盘价不一致 {code}")
        total += len(dates)
        first = math.floor(len(dates) * meta["config"]["split"])
        for h in (5, 20, 60):
            outcomes = {t: reprice(close[t + 1 : t + 2 + h]) for t in range(first, len(close) - h - 1)}
            for row in rows:
                if row["代码"] != code or int(row["horizon"]) != h:
                    continue
                if (
                    row["period"] != "test"
                    or dates[first] != row["start"]
                    or dates[-1] != row["cutoff"]
                ):
                    raise ValueError(f"样本日期不一致。请在相同快照与参数下生成报告 {code}")
                nonempty += audit_group(row, history, outcomes)
    print(
        f"核对 {len(codes)} 个基准，{total:,} 个收盘价，{len(rows)} 行。"
        f"有样本 {nonempty} 行，空组 {len(rows) - nonempty} 行。全部相符。"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="独立核验本机报表的事件分组、收益、回撤与波动率")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--report", type=Path, default=ROOT / "artifacts" / "各指标检验.csv")
    args = parser.parse_args()
    connection = sqlite3.connect((HOME / "prism.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    try:
        audit(connection, args.report, args.port)
    finally:
        connection.close()
