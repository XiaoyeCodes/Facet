"""Independent post-launch event study for the market-wide retail proxy.

The benchmark supplies returns, drawdowns, volatility and the control variables.
The three-component score is computed upstream using only available releases.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import validation as v

_SPLIT = 0.7
_HORIZONS = (5, 20, 60)
_THRESHOLD = 80


def _increment(frame: pd.DataFrame, score: np.ndarray) -> list[dict]:
    """Use pre-specified controls and paired forecast errors on the same dates."""
    close, _, cut = v._prepare(frame, _SPLIT)
    price = v._history(close)
    with_fear = np.column_stack((price, v._score(frame, "fear")))
    rows = []
    for h in _HORIZONS:
        returns, drawdown, volatility = v._outcomes(close, h).T
        row = {"horizon": h, "drawdown": {}, "volatility": {}}
        for key, controls in (("price", price), ("with_fear", with_fear)):
            row[key] = v._compare(returns, controls, score, cut, h)
            row["drawdown"][key] = v._compare(drawdown, controls, score, cut, h)
            row["volatility"][key] = v._compare(volatility, controls, score, cut, h)
        rows.append(row)
    return rows


def summary(frame: pd.DataFrame) -> dict:
    """Start the 70/30 clock with the first valid score, retaining every later slot.

    Pass Book.full, including rows where the benchmark close is unavailable.
    The shared validator discards any path touching an invalid close, purges
    cross-boundary training outcomes and waits for exits before refitting.
    """
    _, dates, _ = v._prepare(frame, _SPLIT)
    score = v._score(frame, "frenzy")
    positions = np.flatnonzero(np.isfinite(score))
    start = int(positions[0]) if len(positions) else len(frame)
    study = frame.iloc[start:]
    report = v.evaluate(
        study, "frenzy", split=_SPLIT, horizons=_HORIZONS, threshold=_THRESHOLD
    )
    # Keep the same event statistics and sensitivity fields as the generic
    # backtest page. Its full list of individual events is unnecessary here.
    report.pop("events")
    report["rows"] = [
        r for r in report["rows"] if r["group"] in ("eligible", "high", "low")
    ]
    report.update(
        start=dates[start] if len(study) else None,
        end=dates[-1] if len(study) else None,
        last_score_date=dates[positions[-1]] if len(positions) else None,
        increment=_increment(study, score[start:]),
    )
    if not len(study):
        report["warnings"] = ["尚无有效的散户狂热指数，暂不能检验其后续表现。"]
    return report
