"""Point-in-time event studies and expanding-window forecast comparisons.

The caller supplies one row per A-share session and only information that
was public by that evening in Beijing.  See docs/backtesting.md for units.
"""

from __future__ import annotations

import math
from decimal import Decimal
from numbers import Integral

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

_ANNUAL = 100 * math.sqrt(252)
_MIN_INFERENCE = 20
_MIN_TRAIN = 60
_MIN_WINDOWS = 5
_BOOT_REPS = 2_000
_BOOT_MIN = 1_900
_BOOT_SEED = 20261222


def _positive(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral) or value < 1:
        raise ValueError(f"{name} 须为正整数")
    return int(value)


def _number(value: float) -> float | None:
    return float(value) if math.isfinite(value) else None


def _values(frame: pd.DataFrame, column: str) -> np.ndarray:
    return pd.to_numeric(frame[column], errors="coerce").to_numpy(
        dtype=float, na_value=np.nan, copy=True
    )


def _score(frame: pd.DataFrame, name: str) -> np.ndarray:
    if not isinstance(name, str) or not name or name == "close":
        raise ValueError("请选择 close 以外的指标列")
    if name not in frame:
        return np.full(len(frame), np.nan)
    values = _values(frame, name)
    values[(values < 0) | (values > 100)] = np.nan
    return values


def _prepare(frame: pd.DataFrame, split: float) -> tuple[np.ndarray, list[str], int]:
    if not 0 < split < 1:
        raise ValueError("split 须在 0 与 1 之间")
    # The upstream aligner has no calendar or columns before its first quote.
    if not len(frame):
        return np.empty(0), [], 0
    if "close" not in frame or not frame.columns.is_unique:
        raise ValueError("须有 close 列，且列名不能重复")
    index = frame.index
    if not isinstance(index, pd.DatetimeIndex):
        raise ValueError("须传入按交易日升序排列的 DatetimeIndex")
    if index.tz is not None:
        index = index.tz_convert("Asia/Shanghai")
    if index.hasnans or not index.is_monotonic_increasing or index.normalize().has_duplicates:
        raise ValueError("交易日不能缺失、重复或乱序")
    close = _values(frame, "close")
    close[~np.isfinite(close) | (close <= 0)] = np.nan
    cut = int(Decimal(str(split)) * len(index))
    return close, index.strftime("%Y-%m-%d").tolist(), cut


def _history(close: np.ndarray) -> np.ndarray:
    """Lagged 1- and 20-session simple returns and 20-session volatility."""
    controls = np.full((len(close), 3), np.nan)
    if len(close) > 20:
        windows = sliding_window_view(close, 21)
        with np.errstate(over="ignore", invalid="ignore"):
            controls[20:, 0] = (close[20:] / close[19:-1] - 1) * 100
            controls[20:, 1] = (close[20:] / close[:-20] - 1) * 100
            controls[20:, 2] = np.diff(np.log(windows), axis=1).std(axis=1, ddof=1) * _ANNUAL
        controls[~np.isfinite(controls).all(axis=1)] = np.nan
    return controls


def _outcomes(close: np.ndarray, h: int) -> np.ndarray:
    """Return, peak-to-trough drawdown, annualized daily log volatility."""
    out = np.full((len(close), 3), np.nan)
    if len(close) < h + 2:
        return out
    paths = sliding_window_view(close[1:], h + 1)
    # Bound peak temporary memory even for a long custom horizon.
    step = max(1, 250_000 // (h + 1))
    for start in range(0, len(paths), step):
        chunk = paths[start : start + step]
        keep = np.isfinite(chunk).all(axis=1) & np.isfinite(close[start : start + len(chunk)])
        path = chunk[keep]
        positions = start + np.flatnonzero(keep)
        with np.errstate(over="ignore", invalid="ignore"):
            out[positions, 0] = (path[:, -1] / path[:, 0] - 1) * 100
            peak = np.maximum.accumulate(path, axis=1)
            out[positions, 1] = (np.min(path / peak, axis=1) - 1) * 100
            if h > 1:
                daily = np.diff(np.log(path), axis=1)
                out[positions, 2] = daily.std(axis=1, ddof=1) * _ANNUAL
    out[~np.isfinite(out[:, 0])] = np.nan
    return out


def _thin(positions: np.ndarray, h: int) -> np.ndarray:
    """Earliest first, with at most one shared price and no shared return."""
    selected = []
    next_day = 0
    for t in positions:
        if t >= next_day:
            selected.append(t)
            next_day = t + h
    return np.asarray(selected, dtype=int)


def _inference(returns, group, eligible, mean, reference, h):
    # The group is part of the reference. Estimate their covariance jointly
    # on the session clock, preserving every gap in signal coverage.
    influence = np.zeros_like(returns)
    influence[eligible] = (reference - returns[eligible]) / len(eligible)
    influence[group] += (returns[group] - mean) / len(group)
    # Bartlett HAC with lag h. Squared moving sums give the same weights
    # as summing h lagged autocovariances, including the two padded edges.
    prefix = np.cumsum(np.pad(influence, (h + 1, h)))
    sums = prefix[h + 1 :] - prefix[: -h - 1]
    se = np.linalg.norm(sums) / math.sqrt(h + 1)
    if not math.isfinite(se) or se <= 1e-12:
        return {}
    delta = mean - reference
    return {
        "ci_low": _number(delta - 1.959963984540054 * se),
        "ci_high": _number(delta + 1.959963984540054 * se),
        "p_value": math.erfc(abs(delta) / (se * math.sqrt(2))),
    }


def _bootstrap(returns, eligible, comparisons, h):
    """Paired moving-block intervals on matured test dates, for all cutoffs."""
    candidates = [(row, mask) for row, mask in comparisons if row["p_value"] is not None]
    if not candidates:
        return
    # Preserve internal gaps on the trading clock. Empty dates contribute
    # neither an observation nor a return, even inside a selected block.
    observed = np.flatnonzero(eligible)
    span = slice(observed[0], observed[-1] + 1)
    eligible = eligible[span]
    n = len(eligible)
    block = max(20, 2 * h)
    full, tail = divmod(n, block)
    if full < 12:
        return

    def coverage(mask):
        return mask[: full * block].reshape(full, block).any(axis=1).sum()

    rows, masks = [], [eligible]
    for row, mask in candidates:
        group = mask[span]
        if min(coverage(group), coverage(eligible & ~group)) >= 8:
            rows.append(row)
            masks.append(group)
    if not rows:
        return

    # Joint counts and sums for eligible and each group. Resample original
    # labeled returns, never recompute paths across artificial block joins.
    include = np.column_stack(masks)
    values = np.where(eligible, returns[span], 0.0)
    stats = np.column_stack((include, include * values[:, None]))
    prefix = np.vstack((np.zeros(stats.shape[1]), stats.cumsum(axis=0)))
    blocks = prefix[block:] - prefix[:-block]
    rng = np.random.Generator(np.random.PCG64(_BOOT_SEED + h))
    starts = rng.integers(len(blocks), size=(full + bool(tail), _BOOT_REPS))
    # Accumulate a whole batch of replicates and cutoffs at a time, avoiding
    # a 3-D copy of all the resampled blocks.
    totals = np.zeros((_BOOT_REPS, stats.shape[1]))
    for start in starts[:full]:
        totals += blocks.take(start, axis=0)
    if tail:
        last = starts[-1]
        totals += prefix[last + tail] - prefix[last]
    counts, sums = np.hsplit(totals, 2)
    for i, row in enumerate(rows, start=1):
        valid = (counts[:, i] >= 5) & (counts[:, 0] - counts[:, i] >= 5)
        delta = sums[valid, i] / counts[valid, i] - sums[valid, 0] / counts[valid, 0]
        delta = delta[np.isfinite(delta)]
        if len(delta) >= _BOOT_MIN:
            lo, hi = np.quantile(delta, [0.025, 0.975])
            if np.isfinite([lo, hi]).all() and hi - lo > 1e-12:
                row.update(
                    boot_low=float(lo), boot_high=float(hi), boot_block=block, boot_reps=len(delta)
                )


def _summary(out, mask, eligible, group, period, h, min_events):
    pos = np.flatnonzero(mask)
    selected = _thin(pos, h)
    n, m = len(pos), len(selected)
    row = {
        "horizon": h,
        "period": period,
        "group": group,
        "n": n,
        "n_nonoverlap": m,
        "sufficient": m >= min_events,
        "overlap_pct": None,
        "mean_return": None,
        "median_return": None,
        "mean_drawdown": None,
        "mean_volatility": None,
        "win_rate": None,
        "nonoverlap_return": None,
        "excess_return": None,
        "ci_low": None,
        "ci_high": None,
        "p_value": None,
        "boot_low": None,
        "boot_high": None,
        "boot_block": None,
        "boot_reps": None,
    }
    if n:
        returns = out[:, 0]
        mean = returns[pos].mean()
        row.update(
            overlap_pct=100 * (n - m) / n,
            mean_return=_number(mean),
            median_return=_number(np.median(returns[pos])),
            mean_drawdown=_number(out[pos, 1].mean()),
            mean_volatility=_number(out[pos, 2].mean()) if h > 1 else None,
            win_rate=float(np.mean(returns[pos] > 0) * 100),
            nonoverlap_return=_number(returns[selected].mean()),
        )
        if eligible.any():
            reference = returns[eligible].mean()
            row["excess_return"] = _number(mean - reference)
            minimum = max(min_events, _MIN_INFERENCE)
            if group in ("high", "low") and m >= minimum:
                others = _thin(np.flatnonzero(eligible & ~mask), h)
                if len(others) >= minimum:
                    row.update(_inference(returns, pos, np.flatnonzero(eligible), mean, reference, h))
    return row, selected


def evaluate(
    frame: pd.DataFrame,
    signal: str,
    *,
    split: float = 0.7,
    horizons=(5, 20, 60),
    threshold: float = 80,
    min_events: int = 5,
) -> dict:
    """Summarize score extremes, baselines, threshold checks and event paths."""
    close, dates, cut = _prepare(frame, split)
    score = _score(frame, signal)
    min_events = _positive(min_events, "min_events")
    horizons = list(dict.fromkeys(_positive(h, "horizon") for h in horizons))
    if not horizons or not 50 < threshold <= 100:
        raise ValueError("至少需要一个窗口，且须满足 50 < threshold ≤ 100")
    threshold = float(threshold)
    levels = sorted({70.0, 80.0, 90.0, threshold})
    # Preserve the inclusive low cutoff, e.g. θ = 90.2 must include 9.8.
    lows = {level: float(100 - Decimal(str(level))) for level in levels}
    day = np.arange(len(close))
    momentum = _history(close)[:, 1]
    rows, events, sensitivity, warnings = [], [], [], []
    for h in horizons:
        out = _outcomes(close, h)
        market = np.isfinite(out[:, 0])
        train = market & (day < cut - h - 1)
        test = market & (day >= cut)
        chosen = {period: np.zeros(len(close), bool) for period in ("all", "train", "test")}
        for period, sample in (("all", market), ("train", train), ("test", test)):
            eligible = sample & np.isfinite(score)
            groups = {
                "market": sample,
                "eligible": eligible,
                "mom_up": eligible & (momentum > 0),
                "mom_down": eligible & (momentum <= 0),
                "high": eligible & (score >= threshold),
                "low": eligible & (score <= lows[threshold]),
            }
            primary = {}
            for group, mask in groups.items():
                row, kept = _summary(out, mask, eligible, group, period, h, min_events)
                rows.append(row)
                if group in ("high", "low"):
                    primary[group] = row
                    chosen[period][kept] = True
            if period == "test":
                checks = []
                matured = slice(cut, -h - 1)
                for level in levels:
                    for group, extreme in (("high", score >= level), ("low", score <= lows[level])):
                        mask = eligible & extreme
                        if level == threshold:
                            row = primary[group]
                        else:
                            row, _ = _summary(out, mask, eligible, group, period, h, min_events)
                        checks.append((level, row, mask[matured]))
                _bootstrap(
                    out[matured, 0], eligible[matured], [(row, mask) for _, row, mask in checks], h
                )
                sensitivity.extend(dict(row, threshold=level) for level, row, _ in checks)
        extremes = market & ((score >= threshold) | (score <= lows[threshold]))
        for t in np.flatnonzero(extremes):
            period = "test" if test[t] else "train" if train[t] else "purged"
            end = t + h + 1
            events.append(
                {
                    "horizon": h,
                    "period": period,
                    "group": "high" if score[t] >= threshold else "low",
                    "date": dates[t],
                    "entry_date": dates[t + 1],
                    "exit_date": dates[end],
                    "score": float(score[t]),
                    "entry_close": float(close[t + 1]),
                    "exit_close": float(close[end]),
                    "return_pct": float(out[t, 0]),
                    "drawdown_pct": float(out[t, 1]),
                    "volatility_pct": _number(out[t, 2]),
                    "nonoverlap": bool(period != "purged" and chosen[period][t]),
                    "nonoverlap_all": bool(chosen["all"][t]),
                }
            )
    n_scores = int(np.isfinite(score).sum())
    if not np.isfinite(close).any():
        warnings.append("没有有效收盘价，暂时无法计算未来收益。")
    elif not n_scores:
        warnings.append("没有有效历史分数，暂时只能展示市场样本。")
    elif n_scores < len(close):
        warnings.append("可比日只含有效分数，覆盖变化或选择性缺失可能影响比较。")
    if np.isnan(close).any():
        warnings.append("收盘价缺失或无效，涉及这些日期的窗口已排除。")
    if any(
        r["period"] == "test" and r["group"] in ("high", "low") and not r["sufficient"] for r in rows
    ):
        warnings.append(f"部分样本外分组不足 {min_events} 个非重叠窗口，仅作描述。")
    warnings.extend(
        [
            "连续信号会重复使用同一段行情。跨分界事件只进入全样本。",
            "均值差的双侧 p 值采用 HAC 近似。样本外另列移动区块重抽区间，两种方法均未校正多重检验。",
            "阈值与期限仅作敏感性对照。按结果挑参数会高估效果，关联也不能证明因果。",
        ]
    )
    return {
        "signal": signal,
        "split": float(split),
        "split_date": dates[cut] if dates else None,
        "threshold": threshold,
        "min_events": min_events,
        "n_days": len(close),
        "n_scores": n_scores,
        "horizons": horizons,
        "rows": rows,
        "sensitivity": sensitivity,
        "events": sorted(events, key=lambda e: (e["date"], e["horizon"])),
        "warnings": warnings,
    }


def _peer(name, scores, train):
    """Choose by training-period co-movement alone, never by forecast fit."""
    best, correlation, count = None, None, 0
    for other, series in scores.items():
        if name == other:
            continue
        common = train & np.isfinite(scores[name]) & np.isfinite(series)
        n = int(common.sum())
        if n < _MIN_INFERENCE:
            continue
        x, y = scores[name][common], series[common]
        if np.ptp(x) < 1e-12 or np.ptp(y) < 1e-12:
            continue
        r = float(np.corrcoef(x, y)[0, 1])
        if correlation is None or abs(r) > abs(correlation):
            best, correlation, count = other, r, n
    return best, correlation, count


def _forecasts(x, y, days, first, h):
    """Paired OLS forecasts, with the candidate always in the last column.

    Each row of the cumulative cross-products represents a prefix fit.
    searchsorted excludes labels whose exit is on or after forecast day t.
    Days spanning the initial split have already been removed.
    """
    ends = np.searchsorted(days, days[first:] - h - 1, side="left")
    xy = np.column_stack((x, y))
    stats = np.cumsum(x[:, :, None] * xy[:, None, :], axis=0)[ends - 1]
    predictions = []
    for size in (x.shape[1] - 1, x.shape[1]):
        coefficients = np.linalg.solve(stats[:, :size, :size], stats[:, :size, -1:])
        predictions.append(np.einsum("ij,ij->i", x[first:, :size], coefficients[:, :, 0]))
    return np.column_stack(predictions)


def _compare(y, controls, score, cut, h):
    """Use exactly the same estimation and scoring dates for both models."""
    features = np.column_stack((controls, score))
    usable = np.isfinite(y) & np.isfinite(features).all(axis=1)
    day = np.arange(len(y))
    train = np.flatnonzero(usable & (day < cut - h - 1))
    test = np.flatnonzero(usable & (day >= cut))
    first = len(train)
    n_test_windows = len(_thin(test, h))
    result = {
        "n_train": first,
        "n_test": len(test),
        "n_nonoverlap": n_test_windows,
        "baseline_rmse": None,
        "model_rmse": None,
        "delta_r2": None,
        "status": "insufficient",
        "warnings": [],
    }
    warnings = result["warnings"]
    if first < _MIN_TRAIN or len(_thin(train, h)) < _MIN_WINDOWS or n_test_windows < _MIN_WINDOWS:
        warnings.append("历史不足。开发期至少 60 条记录，开发期与样本外各至少 5 个非重叠窗口。")
        return result
    if np.ptp(score[train]) < 1e-12:
        result["status"] = "constant"
        warnings.append("开发期分数没有变化，无法识别其增量。")
        return result

    # Freeze scaling on the initial training data. No standardization,
    # parameter selection or missing-value imputation using the test set.
    days = np.concatenate((train, test))
    scale = features[train].std(axis=0)
    try:
        if (scale < 1e-12).any():
            raise np.linalg.LinAlgError
        z = (features[days] - features[train].mean(axis=0)) / scale
        x = np.column_stack((np.ones(len(days)), z))
        if np.linalg.cond(x[:first]) > 1e6:
            raise np.linalg.LinAlgError
        predictions = _forecasts(x, y[days], days, first, h)
        baseline, model = np.sqrt(np.mean((predictions - y[test, None]) ** 2, axis=0))
        if not np.isfinite([baseline, model]).all():
            raise np.linalg.LinAlgError
    except np.linalg.LinAlgError:
        result["status"] = "collinear"
        warnings.append("控制项缺少变化、存在共线性或拟合不稳定，暂停报告增量。")
        return result
    if baseline <= 1e-12:
        warnings.append("基准误差接近零，无法计算相对改善。")
        return result
    result.update(
        status="ok",
        baseline_rmse=float(baseline),
        model_rmse=float(model),
        delta_r2=_number(100 * (1 - (model / baseline) ** 2)),
    )
    if n_test_windows < _MIN_INFERENCE:
        warnings.append("样本外非重叠窗口少于 20 个，误差比较容易受个别行情影响。")
    warnings.append("增量只衡量同日样本外预测误差的变化，不能证明因果或统计显著性。")
    return result


def independent(
    frame: pd.DataFrame,
    signals: list[str],
    *,
    split: float = 0.7,
    horizon: int = 20,
) -> list[dict]:
    """Measure incremental OOS R² against price controls and a related peer."""
    close, dates, cut = _prepare(frame, split)
    h = _positive(horizon, "horizon")
    scores = {name: _score(frame, name) for name in signals}
    y = _outcomes(close, h)[:, 0]
    controls = _history(close)
    train = (np.arange(len(close)) < cut - h - 1) & np.isfinite(y)
    results = []
    for name, score in scores.items():
        peer, correlation, count = _peer(name, scores, train)
        item = _compare(y, controls, score, cut, h)
        item.update(
            signal=name,
            horizon=h,
            split_date=dates[cut] if dates else None,
            max_corr=correlation,
            peer=peer,
            n_common=count,
            peer_test=None,
        )
        if peer is not None:
            augmented = np.column_stack((controls, scores[peer]))
            item["peer_test"] = _compare(y, augmented, score, cut, h)
            if abs(correlation) >= 0.8:
                item["warnings"].append(
                    "与其他指标高度相关，可能重复计量。请同时检查纳入同伴后的增量。"
                )
        elif len(scores) > 1:
            item["warnings"].append("无足够共同历史或分数缺少变化，暂不能判断与其他指标的重合度。")
        results.append(item)
    return results
