"""Causal indicators. Descriptive event labels never enter the model frame."""

from __future__ import annotations

import math
from bisect import bisect_left
from collections import defaultdict

import numpy as np
import pandas as pd

from .settings import instant

SIGNALS = {
    "fear": "恐惧与贪婪",
    "frenzy": "散户狂热指数",
    "temperature": "综合市场温度",
    "pe_rank": "滚动 PE 分位",
    "price_core": "三项交易情绪对照",
    "yield_gap_rank": "股债收益率差分位",
    "pb_rank": "PB 分位",
    "xhs": "小红书指数",
    "xhs_volume": "小红书讨论量分位",
    "xhs_jump": "小红书讨论量突增",
    "xhs_authors": "小红书新增作者分位",
    "broad": "宝妈指数",
    "allin": "梭哈意愿分位",
    "hot_and_rich": "高估值与情绪共振",
    "view": "李大霄观点 · 留痕",
    "review": "李大霄观点 · 回顾",
    "momentum_score": "市场动量",
    "volatility_score": "低波动偏好",
    "activity_score": "交易活跃度",
    "breadth_score": "市场宽度",
    "margin_score": "融资活跃度",
    "volume_score": "相对成交量",
    "turnover_score": "换手率",
    "weibo": "微博情绪",
    "douyin": "抖音情绪",
    "vix_rank": "VIX 分位（高为恐慌）",
}
WEIGHTS = ["momentum", "volatility", "activity", "breadth", "margin"]
UNITS = {
    "close": "点",
    "amount": "元",
    "volume": "股",
    "pe": "倍",
    "pb": "倍",
    "vix": "点",
    "turnover": "%",
    "breadth": "%",
    "margin_buy": "元",
    "bond10": "%",
    "yield_gap": "个百分点",
}
PLATFORMS = {"xhs": "小红书", "weibo": "微博", "douyin": "抖音", "broad": "宝妈指数", "v2ex": "V2EX"}


def finite(x, digits=4):
    if x is None or not math.isfinite(float(x)):
        return None
    return round(float(x), digits)


def records(df):
    # Avoid js NaN, preserve deferred rounding and index alignment.
    import json

    return json.loads(
        df.rename_axis("date")
        .reset_index()
        .to_json(orient="records", date_format="iso", double_precision=6)
    )


def percentile(s: pd.Series, window: int, minimum: int):
    """Midrank against ONLY the preceding 'window' trading slots, ignoring nulls."""
    roll = s.rolling(int(window) + 1, min_periods=int(minimum) + 1)
    count = roll.count() - 1
    return ((roll.rank(method="average") - 1) / count * 100).where(s.notna())


def align(observations, cutoff, start, calendar=None):
    """A signal date ends at 23:59:59 BJT. Do not backfill non-trading slots."""
    days = sorted(
        {
            r["day"]
            for r in observations
            if r["series"] == "close"
            and start <= r["day"]
            and r["available"] <= cutoff
            and r["available"][:10] <= r["day"]
            and r["value"] > 0
        }
    )
    if not days:
        return pd.DataFrame(), {}, {}
    if calendar:
        # Reserve the actual slots even if a close was lost. A delayed release
        # may not slide across an interior gap to another signal date.
        first, last = days[0], days[-1]
        days = sorted(set(days).union(d for d in calendar if first <= d <= last))
    positions = {day: i for i, day in enumerate(days)}
    n = len(days)
    values = {k: [np.nan] * n for k in UNITS}
    provenance = defaultdict(dict)
    published = defaultdict(dict)
    for r in observations:
        k, d = r["series"], r["day"]
        if r["available"] > cutoff or k not in UNITS:
            continue
        if k in ("pe", "pb", "volume", "close", "vix", "margin_buy", "amount") and r["value"] <= 0:
            continue
        if (
            d < days[0]
            or (k == "bond10" and calendar and d not in calendar)
            or (k == "bond10" and not calendar and d not in positions)
        ):
            continue
        published[k][d] = r
        ix = bisect_left(days, max(d, r["available"][:10]))
        if ix >= n:
            continue
        # Newly backfilled estimates are not today's trading signal.
        if ix - bisect_left(days, d) > (6 if k in ("pe", "pb") else 2):
            continue
        if days[ix] in provenance[k] and provenance[k][days[ix]]["day"] >= d:
            continue
        values[k][ix] = float(r["value"])
        provenance[k][days[ix]] = r
    # Match by original observation date, then wait for the later public release.
    # A quiet weekend in the stock market does not create another comparable yield.
    for day, pe in published.get("pe", {}).items():
        bond = published.get("bond10", {}).get(day)
        if not bond:
            continue
        available = max(bond["available"], pe["available"])
        gap = dict(
            pe,
            series="yield_gap",
            value=100.0 / pe["value"] - bond["value"],
            available=available,
            seen=max(bond.get("seen", ""), pe.get("seen", "")),
            source=pe["source"] + " + " + bond["source"],
            bond_url=bond["url"],
            pe=pe["value"],
            bond10=bond["value"],
        )
        published["yield_gap"][day] = gap
        ix = bisect_left(days, available[:10])
        if day in positions and ix < n and 0 <= ix - positions[day] <= 6:
            values["yield_gap"][ix] = gap["value"]
            provenance["yield_gap"][days[ix]] = gap
    df = pd.DataFrame(values, index=pd.to_datetime(days))
    return df, dict(provenance), dict(published)


def add_factors(prices, cfg):
    df = prices.copy()
    c, v, m = df.close, df.volume, df.margin_buy
    w, minimum = cfg["rank_days"], cfg["rank_min"]
    ma = c.rolling(cfg["trend_days"]).mean()
    df["change"] = 100 * c.pct_change(fill_method=None)
    df["momentum"] = 100 * (c / ma - 1)
    df["volatility"] = np.log(c).diff().rolling(cfg["vol_days"]).std(ddof=1) * np.sqrt(252) * 100
    df["relative_volume"] = v / v.shift(1).rolling(20).median()
    df["margin"] = m / m.shift(1).rolling(20, min_periods=15).median()
    for name, col in (
        ("momentum", "momentum"),
        ("volatility", "volatility"),
        ("volume", "relative_volume"),
        ("turnover", "turnover"),
        ("breadth", "breadth"),
        ("margin", "margin"),
        ("vix", "vix"),
    ):
        p = percentile(df[col], w, minimum)
        df["vix_rank" if name == "vix" else name + "_score"] = 100 - p if name == "volatility" else p
    df["activity_score"] = df[["volume_score", "turnover_score"]].mean(axis=1)
    for col in ["pe", "pb", "yield_gap"]:
        df[col + "_rank"] = percentile(df[col], cfg["valuation_days"], cfg["valuation_min"])
    weights = pd.Series(cfg["fear_weights"], dtype=float)
    weights = weights / weights.sum()
    components = df[[k + "_score" for k in WEIGHTS]].copy()
    components.columns = WEIGHTS
    df["fear_coverage"] = components.notna().mul(weights, axis=1).sum(axis=1)
    valid = components[["momentum", "volatility", "activity"]].notna().all(axis=1)
    weighted = components.mul(weights, axis=1).div(df.fear_coverage.replace(0, np.nan), axis=0)
    for k in WEIGHTS:
        df[k + "_contribution"] = weighted[k].where(valid)
    df["fear"] = weighted.sum(axis=1, min_count=3).where(valid)
    # Independent comparison on the three stable historical pillars.
    permanent = ["momentum", "volatility", "activity"]
    core = components[permanent].assign(activity=df.volume_score)
    df["price_core"] = (
        core.mul(weights[permanent], axis=1).sum(axis=1, min_count=3) / weights[permanent].sum()
    )
    df["drawdown"] = 100 * (c / c.cummax() - 1)
    return df


def opinion_days(opinions, days, mode="live"):
    """Never promote an old statement to a new signal just because we found it today."""
    eligible = defaultdict(list)
    for r in opinions:
        if not (r.get("eligible") and r.get("verified") and r.get("direction") is not None):
            continue
        stamp = r.get("source_available_at") or r["published_at"]
        source_day = max(instant(r["published_at"]), instant(stamp))[:10]
        i = bisect_left(days, source_day)
        if i >= len(days) or source_day < days[0]:
            continue
        if mode == "live" and instant(r["available_at"])[:10] > days[i]:
            continue
        eligible[days[i]].append(r)
    return {day: 50.0 + 25 * sum(r["direction"] for r in rr) / len(rr) for day, rr in eligible.items()}


def compose(frame, social, opinions, cfg, calendar=None):
    df = frame.copy()
    days = df.index.strftime("%Y-%m-%d").tolist()
    by_platform = defaultdict(dict)
    for row in social:
        by_platform[row["platform"]][row["date"]] = row
    for col, platform, key in [
        ("xhs", "xhs", "score"),
        ("broad", "broad", "score"),
        ("weibo", "weibo", "score"),
        ("douyin", "douyin", "score"),
        ("allin", "broad", "allin_rank"),
        ("xhs_volume", "xhs", "volume_rank"),
        ("xhs_jump", "xhs", "jump_score"),
        ("xhs_authors", "xhs", "new_author_rank"),
    ]:
        df[col] = np.array([by_platform[platform].get(d, {}).get(key) for d in days], dtype=float)
    for col, mode in [("view", "live"), ("review", "review")]:
        values = opinion_days(opinions, calendar or days, mode)
        df[col] = [values.get(d, np.nan) for d in days]
    w = cfg["temperature_weights"]
    df["temperature"] = (df.fear * w["fear"] + df.broad * w["broad"]) / sum(w.values())
    # Joint high tail iff both scores cross the threshold, never a third weight.
    df["hot_and_rich"] = np.minimum(df.pe_rank, df.broad)
    return df


def crash_events(frame, published, threshold):
    """Purely retrospective state machine. End drawdown after recovering the high
    or rebounding enough to undo a threshold-sized loss from a running trough."""
    prices = frame.close.values
    dates = frame.index.strftime("%Y-%m-%d").tolist()

    def point(pos):
        if pos < 0 or pos >= len(prices):
            return None
        d = dates[pos]
        p = {"date": d, "close": finite(prices[pos])}
        for field in ("pe", "pb"):
            row = published.get(field, {}).get(d)
            p[field] = finite(row["value"]) if row else None
        return p

    events = []
    high = 0
    trigger = low = None

    def event(end=None):
        return {
            "pre": point(high - 20),
            "peak": point(high),
            "trigger": point(trigger),
            "low": point(low),
            "recovery": point(end) if end is not None else None,
            "loss": finite(100 * (prices[low] / prices[high] - 1)),
            "sessions": int(low - high),
            "open": end is None,
        }

    for i, p in enumerate(prices):
        if trigger is None:
            if p >= prices[high]:
                high = i
            elif p <= prices[high] * (1 - threshold):
                trigger = low = i
        else:
            if p < prices[low]:
                low = i
            if p >= min(prices[high], prices[low] / (1 - threshold)):
                events.append(event(i))
                high, low, trigger = i, None, None
    if trigger is not None:
        events.append(event())
    return events[::-1]


def neighbors(df, count=6):
    """Descriptive analogues with a completed 60-day future, one per 61 sessions."""
    if df.empty:
        return []
    names = ["pe_rank", "momentum_score", "volatility_score"]
    if pd.notna(df.iloc[-1]["pb_rank"]) and df.pb_rank.count() >= 252:
        names.append("pb_rank")
    data = df[names].to_numpy(float)
    if not np.isfinite(data[-1]).all():
        return []
    distance = np.sqrt(np.mean((data[:-62] - data[-1]) ** 2, axis=1))
    chosen, results = [], []
    for i in np.argsort(distance):
        if not np.isfinite(distance[i]) or any(abs(i - p) <= 60 for p in chosen):
            continue
        chosen.append(i)
        returns = {
            str(h): finite((df.close.iat[i + 1 + h] / df.close.iat[i + 1] - 1) * 100)
            for h in [5, 20, 60]
        }
        results.append(
            {
                "date": df.index[i].date().isoformat(),
                "distance": finite(distance[i]),
                "components": names,
                "returns": returns,
                **{k: finite(df[k].iat[i]) for k in ["pe", "pb", *names]},
            }
        )
        if len(results) >= count:
            break
    return results
