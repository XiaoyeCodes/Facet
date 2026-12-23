"""Non-overlapping, fixed-horizon studies of dip rules and their sensitivity.

Book.full provides the actual exchange calendar, point-in-time factors and the
running drawdown from the benchmark's own high.  The fixed holdout starts on
the same date as the original retail study, even as new dates are appended.
"""

from __future__ import annotations

from bisect import bisect_left
from functools import partial

import numpy as np
import pandas as pd

from . import validation as v

SPLIT_DATE = "2023-06-28"
HORIZONS = (5, 20, 60)
STRATEGIES = ("ice", "turn", "value", "panic", "deep", "combo")
LOWS = (10, 15, 20)
CAPS = (20, 30, 40)
RECOVERY = 20


def _recoveries(dates, score, low):
    """One recovery per excursion, independent of the valuation filter."""
    turn = np.zeros(len(dates), dtype=bool)
    origins = {}
    armed = None
    for i, value in enumerate(score):
        if not np.isfinite(value):
            armed = None
        elif value < low:
            armed = dates[i]
        elif value > RECOVERY and armed is not None:
            # Consume the first recovery even if PE is high or unavailable.
            # A later valuation release cannot revive an earlier signal.
            turn[i] = True
            origins[i] = armed
            armed = None
    return turn, origins, armed


def _contrast(row, original, low, cap):
    """Compare *retained dates*. Earlier qualifying trades can displace others."""
    reference = {e["date"] for e in original["events"]}
    current = {e["date"] for e in row["events"]}
    extra = [e["return_pct"] for e in row["events"] if e["date"] not in reference]
    ret = [e["return_pct"] for e in row["events"]]
    return dict(
        **row,
        low=low,
        cap=cap,
        pair=f"{low}-{cap}",
        wins=sum(r > 0 for r in ret),
        years=len({date[:4] for date in current}),
        ex_best=(sum(ret) - max(ret)) / (len(ret) - 1) if len(ret) > 1 else None,
        added_n=len(extra),
        added_mean=sum(extra) / len(extra) if extra else None,
        dropped_n=len(reference - current),
    )


def _select(mask, complete, h):
    # Commit in signal-date order first. A missing price inside a future
    # holding window cannot free a slot for a later, overlapping signal.
    chosen = v._thin(np.flatnonzero(mask), h)
    return chosen[complete[chosen]]


def _mean(values):
    return v._number(values.mean()) if len(values) else None


def report(frame: pd.DataFrame) -> dict:
    """Return all original rules and every grid point, including empty rows."""
    # Reuse the shared date/price validation only. Never use the rolling split.
    close, dates, _ = v._prepare(frame, split=0.7)
    cut = bisect_left(dates, SPLIT_DATE)
    factors = {k: v._score(frame, k) for k in ("frenzy", "pe_rank", "fear")}
    dd = (
        v._values(frame, "drawdown")
        if "drawdown" in frame
        else np.full(len(frame), np.nan)
    )
    dd[(dd < -100) | (dd > 0)] = np.nan
    factors["drawdown"] = dd
    score, pe = factors["frenzy"], factors["pe_rank"]
    turns = {low: _recoveries(dates, score, low) for low in LOWS}
    turn, origins, armed = turns[10]
    grid = {(low, cap): turns[low][0] & (pe < cap) for low in LOWS for cap in CAPS}
    masks = {
        "ice": score < 10,
        "turn": turn,
        "value": (score < 20) & (pe < 20),
        "panic": (score < 20) & (factors["fear"] < 20),
        "deep": (score < 20) & (factors["drawdown"] < -20),
        "combo": grid[10, 20],
    }
    scored = np.isfinite(factors["frenzy"])
    first = np.flatnonzero(scored)
    positions = np.arange(len(dates))

    def inputs(t):
        return {k: v._number(a[t]) if dates else None for k, a in factors.items()}

    def run(
        strategy,
        mask,
        ice_dates,
        *,
        eligible,
        complete,
        h,
        out,
        period,
        baseline,
        base_thin,
    ):
        candidates = mask & eligible
        kept = _select(candidates, complete, h)
        returns, drawdowns = out[kept, :2].T
        mean = _mean(returns)
        n = len(kept)
        events = [
            dict(
                date=dates[t],
                entry_date=dates[t + 1],
                exit_date=dates[t + h + 1],
                return_pct=float(out[t, 0]),
                drawdown_pct=float(out[t, 1]),
                **inputs(t),
                ice_date=ice_dates.get(t) if strategy in ("turn", "combo") else None,
            )
            for t in kept
        ]
        return {
            "strategy": strategy,
            "period": period,
            "horizon": h,
            "n": n,
            "raw_n": int(np.count_nonzero(candidates & complete)),
            "mean_return": mean,
            "median_return": float(np.median(returns)) if n else None,
            "win_rate": float((returns > 0).mean() * 100) if n else None,
            "mean_drawdown": _mean(drawdowns),
            "worst_drawdown": float(drawdowns.min()) if n else None,
            "worst_return": float(returns.min()) if n else None,
            "baseline": baseline,
            "base_thin": base_thin,
            "excess_return": mean - baseline if n else None,
            "events": events,
        }

    latest = dict(
        **inputs(-1),
        armed_since=armed,
        signals=[key for key, mask in masks.items() if dates and mask[-1]],
    )
    grid_latest = [
        {
            "pair": f"{low}-{cap}",
            "low": low,
            "cap": cap,
            "armed_since": turns[low][2],
            "hit": bool(len(dates) and trigger[-1]),
        }
        for (low, cap), trigger in grid.items()
    ]
    rows, grid_rows = [], []
    for h in HORIZONS:
        out = v._outcomes(close, h)
        complete = np.isfinite(out[:, :2]).all(axis=1)
        periods = {
            "all": scored,
            "train": scored & (positions + 1 + h < cut),
            "test": scored & (positions >= cut),
        }
        for period, eligible in periods.items():
            baseline = _mean(out[eligible & complete, 0])
            base_thin = _mean(out[_select(eligible, complete, h), 0])

            evaluate = partial(
                run,
                eligible=eligible,
                complete=complete,
                h=h,
                out=out,
                period=period,
                baseline=baseline,
                base_thin=base_thin,
            )
            original = evaluate("combo", masks["combo"], origins)
            for strategy, mask in masks.items():
                rows.append(
                    original
                    if strategy == "combo"
                    else evaluate(strategy, mask, origins)
                )
            for (low, cap), mask in grid.items():
                row = (
                    original
                    if (low, cap) == (10, 20)
                    else evaluate("combo", mask, turns[low][1])
                )
                grid_rows.append(_contrast(row, original, low, cap))
    return {
        "start": dates[first[0]] if len(first) else None,
        "end": dates[-1] if len(first) else None,
        "asof": dates[-1] if dates else None,
        "split_date": SPLIT_DATE,
        "latest": latest,
        "rows": rows,
        "grid": {"rows": grid_rows, "latest": grid_latest, "recovery": RECOVERY},
    }
