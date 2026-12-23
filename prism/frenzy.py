"""跨基准的散户狂热度代理。只使用公开行情和融资汇总的首个可用版本。"""

from __future__ import annotations

from bisect import bisect_left

import numpy as np
import pandas as pd

from .factors import finite, percentile

# 中证 1000 正式发布前的回算序列不参与计算，初始化分位时也不使用。
LAUNCH = "2014-10-17"
WINDOW = 252
MINIMUM = 120
_CSI = "https://www.csindex.com.cn/"
_SSE = "https://www.sse.com.cn/market/othersdata/margin/sum/"
_PARTS = {
    "margin": (
        "融资买入强度",
        "%",
        5,
        1,
        "前 5 个交易日逐日计算沪市融资买入额 ÷ 上证指数成交额，取均值。融资含 ETF 等标的。",
        "上交所、中证指数公司",
        _SSE,
    ),
    "share": (
        "小盘成交占比",
        "%",
        5,
        0,
        "含当日近 5 个交易日逐日计算中证 1000 成交额 ÷（中证 1000 成交额 + 沪深 300 成交额），取均值。",
        "中证指数公司",
        _CSI,
    ),
    "spread": (
        "小盘相对涨幅",
        "百分点",
        21,
        0,
        "中证 1000 近 20 个交易日涨跌幅减去沪深 300 同期涨跌幅。",
        "中证指数公司",
        _CSI,
    ),
}
_RAW = ["frenzy_" + key for key in _PARTS]
_RANK = [name + "_rank" for name in _RAW]
_FIELDS = {
    ("ALL", "margin_buy"): "buy",
    ("000001", "amount"): "sh",
    ("000300", "amount"): "large",
    ("000852", "amount"): "small",
    ("000300", "close"): "large_px",
    ("000852", "close"): "small_px",
}


def _inputs(store, days, cutoff):
    # Match numerator and denominator by observation date. Keep the release slot
    # separately, so late data cannot enter an earlier rolling window.
    rows = store.query(
        """SELECT code,series,day,value,available FROM obs
           WHERE day BETWEEN ? AND ? AND available<=? AND (
                (source='sse_margin' AND code='ALL' AND series='margin_buy') OR
                (source='csindex' AND code='000001' AND series='amount') OR
                (source='csindex' AND code IN ('000300','000852') AND series IN ('amount','close')))
           ORDER BY available,id""",
        (days[0], days[-1], cutoff),
    )
    positions = {day: i for i, day in enumerate(days)}
    data = {key: np.full(len(days), np.nan) for key in _FIELDS.values()}
    times = {key: np.full(len(days), -1) for key in _FIELDS.values()}
    for row in rows:
        i = positions.get(row["day"])
        name = _FIELDS[(row["code"], row["series"])]
        if i is None or times[name][i] >= 0:
            continue
        times[name][i] = bisect_left(days, row["available"][:10], lo=i)
        value = row["value"]
        if 0 < value < np.inf:
            data[name][i] = value
    return pd.DataFrame(data), pd.DataFrame(times)


def calculate(store, calendar, cutoff):
    """One score per market session, independent of the chosen return benchmark.

    Calendar and observation dates are Beijing ISO dates. For a historical day,
    admit only releases through that day, capped by the requested cutoff instant.
    """
    index = pd.DatetimeIndex(calendar)
    if not index.is_monotonic_increasing or not index.is_unique:
        raise ValueError("交易日历必须按日期严格递增")
    days = [day for day in calendar if LAUNCH <= day <= cutoff[:10]]
    if not days:
        return pd.DataFrame(index=index, columns=["frenzy", *_RAW, *_RANK], dtype=float)

    p, release = _inputs(store, days, cutoff)
    slots = np.arange(len(days))

    def visible(key, a, b):
        _, _, length, lag, *_ = _PARTS[key]
        latest = np.maximum(release[a], release[b]).rolling(length).max().shift(lag)
        return latest <= slots

    ratios = (100 * p.buy / p.sh).rolling(5).mean().shift(1)
    shares = (100 * p.small / (p.small + p.large)).rolling(5).mean()
    # Require both complete price paths, including the two endpoints. An absent
    # close must not shorten a 20-session horizon or be forward-filled.
    complete = (p.small_px.notna() & p.large_px.notna()).rolling(21).sum().eq(21)
    spread = 100 * (p.small_px / p.small_px.shift(20) - p.large_px / p.large_px.shift(20))
    raw = pd.DataFrame(
        {
            "frenzy_margin": ratios.where(visible("margin", "buy", "sh")),
            "frenzy_share": shares.where(visible("share", "small", "large")),
            "frenzy_spread": spread.where(complete & visible("spread", "small_px", "large_px")),
        }
    )
    for name in _RAW:
        raw[name + "_rank"] = percentile(raw[name], WINDOW, MINIMUM)
    raw["frenzy"] = raw[_RANK].mean(axis=1, skipna=False)
    raw.index = pd.DatetimeIndex(days)
    return raw[["frenzy", *_RAW, *_RANK]].reindex(index)


def detail(frame, day):
    """Return finite JSON fields and the exact raw and percentile windows."""
    day = str(day)[:10]
    stamp = pd.Timestamp(day)
    i = frame.index.get_loc(stamp) if stamp in frame.index else None
    row = frame.iloc[i] if i is not None else {}
    score = finite(row.get("frenzy"), 6)
    components = []
    for key, (name, unit, length, lag, formula, source, url) in _PARTS.items():
        field = "frenzy_" + key
        value = row.get(field)
        rank = finite(row.get(field + "_rank"), 6)
        history = (
            frame[field].iloc[max(0, i - WINDOW) : i].dropna()
            if i is not None
            else pd.Series(dtype=float)
        )
        valid = pd.notna(value)
        start = i - lag - length + 1 if valid else -1
        reason = None
        if day < LAUNCH:
            reason = "中证 1000 尚未正式发布"
        elif i is None:
            reason = "无对应交易日"
        elif not valid:
            reason = "原始数据尚未公布或计算窗口不完整"
        elif rank is None:
            reason = f"历史有效日 {len(history)}，至少需要 {MINIMUM} 日"
        components.append(
            {
                "key": key,
                "name": name,
                "value": finite(value, 8),
                "unit": unit,
                "rank": rank,
                "weight": 1 / 3,
                "contribution": finite(row[field + "_rank"] / 3, 6) if score is not None else None,
                "n": len(history),
                "less": int((history < value).sum()) if valid else None,
                "equal": int((history == value).sum()) if valid else None,
                "from_date": str(history.index[0].date()) if len(history) else None,
                "to_date": str(history.index[-1].date()) if len(history) else None,
                "raw_from": str(frame.index[start].date()) if start >= 0 else None,
                "raw_to": str(frame.index[i - lag].date()) if valid else None,
                "formula": formula,
                "source": source,
                "url": url,
                "reason": reason,
            }
        )
    missing = [part["name"] for part in components if part["rank"] is None]
    return {
        "date": day,
        "score": score,
        "window": WINDOW,
        "minimum": MINIMUM,
        "launch": LAUNCH,
        "reason": ("暂缺" + "、".join(missing) + "的有效分位") if missing else None,
        "components": components,
    }
