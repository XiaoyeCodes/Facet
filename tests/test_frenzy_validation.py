"""Offline regression checks for the compact retail study and its forecast clock."""

import json

import numpy as np
import pandas as pd
import pytest

from prism.frenzy_validation import summary


def _frame(n=500):
    random = np.random.default_rng(991)
    return pd.DataFrame(
        {
            "close": 100 * np.exp(random.normal(0.0002, 0.015, n).cumsum()),
            "frenzy": random.uniform(0, 100, n),
            "fear": random.uniform(0, 100, n),
        },
        index=pd.bdate_range("2000-01-03", periods=n),
    )


def _row(report, h=5, group="high", period="test"):
    return next(
        r
        for r in report["rows"]
        if (r["horizon"], r["group"], r["period"]) == (h, group, period)
    )


def test_clock_starts_with_valid_score_and_preserves_internal_and_trailing_holes():
    data = _frame(120)
    data["frenzy"] = 80.0
    data.iloc[:20, 1] = np.nan
    data.iloc[0:4, 1] = [-1, np.inf, 100.1, -np.inf]
    data.iloc[94, 0] = np.nan
    data.iloc[[87, 103, 119], 1] = np.nan
    before = data.copy(deep=True)
    result = summary(data)
    assert result["start"] == str(data.index[20].date())
    assert result["split_date"] == str(data.index[90].date())
    assert result["last_score_date"] == str(data.index[118].date())
    assert result["end"] == str(data.index[119].date())
    assert (result["n_days"], result["n_scores"]) == (100, 97)
    # The gap in the price path invalidates every event spanning that day.
    good = [t for t in range(90, 114) if 94 not in range(t, t + 7) and t != 103]
    assert _row(result)["n"] == len(good)
    expected = 100 * (data.close.shift(-6) / data.close.shift(-1) - 1).iloc[good]
    assert _row(result)["mean_return"] == pytest.approx(expected.mean())
    assert _row(result)["median_return"] == pytest.approx(expected.median())
    assert _row(result)["excess_return"] == pytest.approx(0)
    assert "events" not in result
    pd.testing.assert_frame_equal(data, before)
    json.dumps(result, allow_nan=False)


def test_next_close_entry_and_threshold_sensitivity_against_all_scored_dates():
    data = _frame(100)
    data["frenzy"] = 55.0
    data.iloc[72:79, 0] = [222, 100, 120, 90, 108, 110, 115]
    data.iloc[[72, 80, 84, 89, 96], 1] = [80, 70, np.nan, 79.99, 100]
    result = summary(data)
    high = _row(result)
    assert high["n"] == high["n_nonoverlap"] == 1
    assert high["mean_return"] == pytest.approx(15)
    assert high["mean_drawdown"] == pytest.approx(-25)
    expected = np.std(np.diff(np.log([100, 120, 90, 108, 110, 115])), ddof=1)
    assert high["mean_volatility"] == pytest.approx(expected * 100 * np.sqrt(252))
    baseline = _row(result, group="eligible")
    assert baseline["n"] == 23
    assert high["excess_return"] == pytest.approx(15 - baseline["mean_return"])
    assert high["ci_low"] is high["boot_low"] is high["p_value"] is None
    assert {
        r["threshold"]: r["n"]
        for r in result["sensitivity"]
        if r["group"] == "high" and r["horizon"] == 5
    } == {70: 3, 80: 1, 90: 0}


def test_replacing_all_holdout_data_cannot_change_training_results():
    data = _frame()
    data.iloc[:100, 1] = np.nan
    before = summary(data)
    cut = 100 + 280
    data.iloc[cut:, :] = [123, 100, 2]
    after = summary(data)
    assert before["split_date"] == after["split_date"] == str(data.index[cut].date())
    assert [r for r in before["rows"] if r["period"] == "train"] == [
        r for r in after["rows"] if r["period"] == "train"
    ]
    for h in (5, 20, 60):
        assert _row(before, h, "eligible", "train")["n"] == 280 - h - 1


def test_increment_matches_direct_expanding_refits_with_realized_labels_only():
    data = _frame(540)
    data.iloc[:40, 1] = np.nan
    data.iloc[60::11, 1] = np.nan
    data.iloc[72::13, 2] = np.nan
    report = summary(data)
    study = data.iloc[40:]
    close = study.close
    h, cut = 5, 350
    increments = report["increment"][0]
    assert increments["horizon"] == h
    days = np.arange(len(study))
    controls = np.column_stack(
        (
            np.ones(len(study)),
            close.pct_change(),
            close.pct_change(20),
            np.log(close).diff().rolling(20).std(),
        )
    )
    targets = np.full((len(study), 3), np.nan)
    for t in range(len(study) - h - 1):
        path = close.to_numpy()[t + 1 : t + h + 2]
        targets[t] = (
            100 * (path[-1] / path[0] - 1),
            100 * (path / np.maximum.accumulate(path) - 1).min(),
            100 * np.sqrt(252) * np.std(np.diff(np.log(path)), ddof=1),
        )
    for tag, base in (
        ("price", controls),
        ("with_fear", np.column_stack((controls, study.fear))),
    ):
        full = np.column_stack((base, study.frenzy))
        valid = np.isfinite(full).all(axis=1) & np.isfinite(targets).all(axis=1)
        train, test = valid & (days + h + 1 < cut), valid & (days >= cut)
        losses = []
        for t in days[test]:
            mature = (train | test) & (days + h + 1 < t)
            errors = []
            for design in (base, full):
                coef = np.linalg.lstsq(design[mature], targets[mature], rcond=None)[0]
                errors.append((design[t] @ coef - targets[t]) ** 2)
            losses.append(errors)
        original, candidate = np.mean(losses, axis=0)
        for i, row in enumerate(
            (increments, increments["drawdown"], increments["volatility"])
        ):
            result = row[tag]
            assert result["status"] == "ok"
            assert result["n_train"] == train.sum()
            assert result["n_test"] == test.sum()
            assert result["delta_r2"] == pytest.approx(
                100 * (1 - candidate[i] / original[i])
            )


@pytest.mark.parametrize("n", [0, 3, 100])
def test_empty_and_unavailable_scores_return_strict_json(n):
    frame = _frame(n).drop(columns="frenzy") if n else pd.DataFrame()
    result = summary(frame)
    assert result["start"] is result["end"] is result["split_date"] is None
    assert result["n_scores"] == result["n_days"] == 0
    assert _row(result)["mean_return"] is None
    assert result["increment"][1]["with_fear"]["delta_r2"] is None
    assert result["warnings"]
    json.dumps(result, allow_nan=False)


def test_holdout_inference_and_missing_fear_do_not_change_the_price_baseline():
    data = _frame(3000)
    report = summary(data)
    assert _row(report)["boot_reps"] >= 1900
    assert _row(report)["boot_low"] < _row(report)["boot_high"]
    comparison = summary(data.drop(columns="fear"))
    assert comparison["rows"] == report["rows"]
    for r1, r2 in zip(report["increment"], comparison["increment"], strict=True):
        assert r1["price"] == r2["price"]
        assert r2["with_fear"]["delta_r2"] is None
        assert r2["with_fear"]["n_test"] == 0


def test_unsorted_or_duplicate_session_rejected_even_in_unscored_prefix():
    data = _frame(200)
    data.iloc[:80, 1] = np.nan
    with pytest.raises(ValueError):
        summary(pd.concat([data.iloc[:2], data]))
