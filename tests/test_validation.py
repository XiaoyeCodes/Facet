"""Synthetic, deterministic checks. No market files, database, web or app fixture."""

import json
import math

import numpy as np
import pandas as pd
import pytest

from prism.validation import evaluate, independent


def _frame(n=360):
    rng = np.random.default_rng(4481)
    return pd.DataFrame(
        {
            "close": 100 * np.exp(rng.normal(0.0002, 0.015, n).cumsum()),
            "score": rng.uniform(0, 100, n),
            "other": rng.uniform(0, 100, n),
        },
        index=pd.bdate_range("2001-01-01", periods=n),
    )


def _row(report, group, h, period="all"):
    return next(
        r for r in report["rows"] if (r["group"], r["horizon"], r["period"]) == (group, h, period)
    )


def test_entry_after_signal_and_peak_before_trough():
    data = _frame(6)
    data["close"] = [999, 100, 120, 90, 108, 101]
    data["score"] = [80, 20, 50, 50, 100, 0]
    result = evaluate(data, "score", horizons=(3, 1))
    h3 = [e for e in result["events"] if e["horizon"] == 3]
    assert [e["group"] for e in h3] == ["high", "low"]
    event = h3[0]
    assert [event["date"], event["entry_date"], event["exit_date"]] == [
        "2001-01-01",
        "2001-01-02",
        "2001-01-05",
    ]
    assert (event["entry_close"], event["exit_close"]) == (100, 108)
    assert event["return_pct"] == pytest.approx(8)
    assert event["drawdown_pct"] == pytest.approx(-25)
    vol = np.std(np.log([1.2, 0.75, 1.2]), ddof=1) * 100 * math.sqrt(252)
    assert event["volatility_pct"] == pytest.approx(vol)
    assert _row(result, "low", 3)["win_rate"] == 0
    assert _row(result, "high", 1)["mean_volatility"] is None
    assert _row(result, "high", 1)["mean_return"] == pytest.approx(20)
    assert _row(result, "high", 1)["p_value"] is None
    assert all(e["volatility_pct"] is None for e in result["events"] if e["horizon"] == 1)


def test_split_purges_all_cross_boundary_labels_and_restarts_thinning():
    data = _frame(20)
    data["score"] = 100
    result = evaluate(data, "score", split=0.5, horizons=[3], min_events=3)
    events = result["events"]
    assert result["split_date"] == data.index[10].date().isoformat()
    assert [e["period"] for e in events] == ["train"] * 6 + ["purged"] * 4 + ["test"] * 6
    assert [i for i, e in enumerate(events) if e["nonoverlap_all"]] == [0, 3, 6, 9, 12, 15]
    assert [i for i, e in enumerate(events) if e["nonoverlap"]] == [0, 3, 10, 13]
    for period in ("train", "test"):
        row = _row(result, "high", 3, period)
        assert (row["n"], row["n_nonoverlap"], row["sufficient"]) == (6, 2, False)
        assert row["overlap_pct"] == pytest.approx(100 * 4 / 6)
        subset = [e["return_pct"] for e in events if e["period"] == period and e["nonoverlap"]]
        assert row["nonoverlap_return"] == pytest.approx(np.mean(subset))
    assert _row(result, "high", 3)["sufficient"] is True
    assert _row(result, "high", 3)["excess_return"] == pytest.approx(0)
    assert _row(result, "high", 3)["p_value"] is None
    data["score"] = [100, 0] * 10
    alternating = evaluate(data, "score", split=0.5, horizons=[3])
    assert all(e["nonoverlap_all"] for e in alternating["events"][:2])


def test_invalid_data_preserves_trading_clock_and_never_fills_scores():
    data = _frame(25)
    data["score"] = pd.array([90] * 19 + [pd.NA, np.inf, 110, -1, 20, 90], dtype="Float64")
    data.loc[data.index[[1, 8, 14]], "close"] = [np.nan, 0, np.inf]
    original = data.copy(deep=True)
    result = evaluate(data, "score", horizons=(3,))
    good = [i for i in range(21) if not {1, 8, 14}.intersection(range(i, i + 5))]
    assert _row(result, "market", 3)["n"] == len(good)
    assert _row(result, "eligible", 3)["n"] == len([i for i in good if i < 19])
    assert result["n_scores"] == 21
    assert [e["date"] for e in result["events"]] == [
        data.index[i].date().isoformat() for i in good if i < 19
    ]
    json.dumps(result, allow_nan=False)
    pd.testing.assert_frame_equal(data, original)


def test_momentum_on_scored_days_uses_only_past_twenty_sessions():
    data = _frame(50)
    data["close"] = np.arange(100.0, 150.0)
    data["score"] = np.nan
    data.loc[data.index[[19, 20, 26, 38]], "score"] = 80
    data.loc[data.index[26], "close"] = 90
    result = evaluate(data, "score", horizons=[2])
    assert _row(result, "eligible", 2)["n"] == 4
    assert _row(result, "mom_up", 2)["n"] == 2
    assert _row(result, "mom_down", 2)["n"] == 1
    assert _row(result, "mom_down", 2)["mean_return"] == pytest.approx((129 / 127 - 1) * 100)


def test_edited_future_does_not_change_training_or_peer_selection():
    data = _frame(500)
    data.loc[data.index[:300], "other"] = 100 - data["score"].iloc[:300]
    before = evaluate(data, "score", split=0.6, horizons=(5, 20))
    peer_before = independent(data, ["score", "other"], split=0.6, horizon=5)[0]
    data.loc[data.index[300:], ["close", "score", "other"]] = [21, 10, 0]
    after = evaluate(data, "score", split=0.6, horizons=(5, 20))
    peer_after = independent(data, ["score", "other"], split=0.6, horizon=5)[0]
    for key in ("events", "rows"):
        assert [r for r in before[key] if r["period"] == "train"] == [
            r for r in after[key] if r["period"] == "train"
        ]
    assert peer_before["max_corr"] == peer_after["max_corr"] == pytest.approx(-1)
    assert peer_before["peer_test"]["status"] == "collinear"
    assert peer_before["n_common"] == 294


def test_sensitivity_and_hac_match_explicit_calendar_lag_covariances():
    data = _frame(1600)
    data.loc[data.index[::7], "score"] = np.nan
    result = evaluate(data, "score", horizons=[5], split=0.5, threshold=75)
    test = data.iloc[800:-6]
    returns = (data.close.shift(-6) / data.close.shift(-1) - 1).iloc[800:-6] * 100
    assert {s["threshold"] for s in result["sensitivity"]} == {70, 75, 80, 90}
    for s in result["sensitivity"]:
        selected = (
            test.score >= s["threshold"] if s["group"] == "high" else test.score <= 100 - s["threshold"]
        )
        assert s["period"] == "test" and s["n"] == selected.sum()
        assert s["mean_return"] == pytest.approx(returns[selected].mean())
    row = _row(result, "high", 5, "test")
    eligible, high = test.score.notna(), test.score >= 75
    reference, mean = returns[eligible].mean(), returns[high].mean()
    influence = (
        (returns - mean) * high / high.sum() - (returns - reference) * eligible / eligible.sum()
    ).to_numpy()
    variance = influence @ influence
    for lag in range(1, 6):
        variance += 2 * (1 - lag / 6) * (influence[lag:] @ influence[:-lag])
    se = math.sqrt(variance)
    delta = mean - reference
    assert row["excess_return"] == pytest.approx(delta)
    assert row["ci_low"] == pytest.approx(delta - 1.95996398454 * se)
    assert row["ci_high"] == pytest.approx(delta + 1.95996398454 * se)
    assert row["p_value"] == pytest.approx(math.erfc(abs(delta / se) / math.sqrt(2)))


_BOOT_KEYS = ("boot_low", "boot_high", "boot_block", "boot_reps")


def test_bootstrap_matches_explicit_draws_of_original_paired_test_days():
    data = _frame(1300)
    # Both internal gaps and an unscored leading/trailing stretch. The last
    # sampled block must be truncated without wrapping a price path.
    data.loc[data.index[::7], "score"] = np.nan
    data.loc[data.index[650:663], "score"] = np.nan
    data.loc[data.index[-15:], "score"] = np.nan
    data.loc[data.index[772], "close"] = np.nan
    result = evaluate(data, "score", split=0.5, horizons=[5], threshold=75)
    price = data.close.to_numpy()
    records = []
    for t in range(650, len(data) - 6):
        good = np.isfinite(price[t : t + 7]).all() and np.isfinite(data.score.iat[t])
        records.append(
            (data.score.iat[t], 100 * (price[t + 6] / price[t + 1] - 1)) if good else (np.nan, np.nan)
        )
    scores, ret = np.array(records).T
    observed = np.flatnonzero(np.isfinite(scores))
    n = observed[-1] + 1 - observed[0]
    assert n % 20
    rng = np.random.Generator(np.random.PCG64(20261222 + 5))
    draws = rng.integers(n - 20 + 1, size=(math.ceil(n / 20), 2000))
    differences = {"high": [], "low": []}
    for starts in draws.T:
        dates = (starts[:, None] + np.arange(20)).ravel()[:n] + observed[0]
        dates = dates[np.isfinite(scores[dates])]
        reference = ret[dates].mean()
        for group, mask in (("high", scores[dates] >= 75), ("low", scores[dates] <= 25)):
            if mask.sum() >= 5 and (~mask).sum() >= 5:
                differences[group].append(ret[dates[mask]].mean() - reference)
    for group, deltas in differences.items():
        row = _row(result, group, 5, "test")
        assert row["boot_block"] == 20
        assert row["boot_reps"] == len(deltas) >= 1900
        assert [row["boot_low"], row["boot_high"]] == pytest.approx(np.percentile(deltas, [2.5, 97.5]))
        assert row["ci_low"] is not None and row["p_value"] is not None
        checking = next(
            s for s in result["sensitivity"] if s["threshold"] == 75 and s["group"] == group
        )
        assert checking == dict(row, threshold=75)
    for row in result["rows"]:
        if row["period"] != "test" or row["group"] not in ("high", "low"):
            assert all(row[key] is None for key in _BOOT_KEYS)
    json.dumps(result, allow_nan=False)


def test_bootstrap_does_not_depend_on_training_values_or_threshold_order():
    data = _frame(3200)
    initial = evaluate(data, "score", split=0.5, horizons=[5, 20])
    data.loc[data.index[:1600], ["score", "close"]] = [0, 10]
    repeated = evaluate(data, "score", split=0.5, horizons=[20, 5], threshold=72)
    for h in (5, 20):
        for group in ("high", "low"):
            row = _row(initial, group, h, "test")
            check = next(
                r
                for r in repeated["sensitivity"]
                if (r["threshold"], r["horizon"], r["group"]) == (80, h, group)
            )
            assert row["boot_block"] == max(20, 2 * h)
            assert all(row[k] == check[k] for k in _BOOT_KEYS)


def test_bootstrap_withheld_for_short_span_or_one_concentrated_episode():
    short = _frame(460)
    short["score"] = [10, 90] * 230
    clustered = _frame(1200)
    clustered["score"] = 10
    clustered.loc[clustered.index[600:720], "score"] = 90
    for data in (short, clustered):
        report = evaluate(data, "score", split=0.5, horizons=[5])
        for group in ("high", "low"):
            row = _row(report, group, 5, "test")
            assert row["p_value"] is not None and row["n_nonoverlap"] >= 20
            assert all(row[k] is None for k in _BOOT_KEYS)
    clustered["close"] = 1
    clustered["score"] = [10, 90] * 600
    row = _row(evaluate(clustered, "score", split=0.5, horizons=[5]), "high", 5, "test")
    assert all(row[k] is None for k in _BOOT_KEYS)


@pytest.mark.parametrize("invalid", [100, 101])
def test_bootstrap_replication_gate_counts_only_supported_pairs(monkeypatch, invalid):
    data = _frame(1800)
    data["score"] = np.repeat([90, 10] * 45, 20)
    rng = np.random.default_rng(372)

    class ForcedDraws:
        def integers(self, high, size):
            draws = rng.integers(high, size=size)
            draws[:, :invalid] = 0  # Every sampled block contains the same side.
            return draws

    monkeypatch.setattr(np.random, "Generator", lambda seed: ForcedDraws())
    result = evaluate(data, "score", split=0.5, horizons=[5])
    for group in ("high", "low"):
        row = _row(result, group, 5, "test")
        if invalid == 100:
            assert row["boot_reps"] == 1900 and row["boot_low"] < row["boot_high"]
        else:
            assert all(row[k] is None for k in _BOOT_KEYS)


def test_expanding_predictions_match_direct_refit_on_mature_labels_only():
    data = _frame(320)
    data.loc[data.index[::8], "score"] = np.nan
    data.loc[data.index[::13], "other"] = np.nan
    h, cut = 5, 192
    result = independent(data, ["score", "other"], horizon=h, split=0.6)[0]
    assert result["peer"] == "other"
    close = data.close
    days = np.arange(len(close))
    target = ((close.shift(-h - 1) / close.shift(-1) - 1) * 100).to_numpy()
    controls = np.column_stack(
        (
            np.ones(len(close)),
            close.pct_change(),
            close.pct_change(20),
            np.log(close).diff().rolling(20).std(),
        )
    )
    for item, baseline in [
        (result, controls),
        (result["peer_test"], np.column_stack((controls, data.other))),
    ]:
        x = np.column_stack((baseline, data.score))
        valid = np.isfinite(x).all(axis=1) & np.isfinite(target)
        train = valid & (days + h + 1 < cut)
        test = valid & (days >= cut)
        assert (item["n_train"], item["n_test"]) == (train.sum(), test.sum())
        errors = []
        for t in days[test]:
            matured = (train | test) & (days + h + 1 < t)
            pair = []
            for design in (baseline, x):
                coef = np.linalg.lstsq(design[matured], target[matured], rcond=None)[0]
                pair.append((design[t] @ coef - target[t]) ** 2)
            errors.append(pair)
        mse = np.mean(errors, axis=0)
        assert item["status"] == "ok"
        assert item["baseline_rmse"] == pytest.approx(math.sqrt(mse[0]))
        assert item["model_rmse"] == pytest.approx(math.sqrt(mse[1]))
        assert item["delta_r2"] == pytest.approx(100 * (1 - mse[1] / mse[0]))


def test_known_lag_predictor_and_redundant_or_absent_factors():
    data = _frame(600)
    # The return from t+1 to t+2 is a deterministic function of score[t].
    data["close"] = 100 * (1 + (data.score.shift(2, fill_value=50) - 50) / 5000).cumprod()
    data["constant"] = 50
    data["copy"] = data.score
    data["lag"] = 50 + data.close.pct_change() * 100
    items = independent(data, ["score", "copy", "constant", "missing", "lag"], horizon=1)
    item = items[0]
    assert item["delta_r2"] == pytest.approx(100)
    assert item["peer"] == "copy"
    assert item["peer_test"]["status"] == "collinear"
    assert item["peer_test"]["delta_r2"] is None
    assert [r["status"] for r in items[2:]] == ["constant", "insufficient", "collinear"]
    assert items[3]["n_test"] == 0
    json.dumps(items, allow_nan=False)


@pytest.mark.parametrize("n", [0, 1, 10, 60])
def test_missing_signal_and_short_history_return_strict_json(n):
    frame = _frame(n)
    report = evaluate(frame, "missing")
    assert report["events"] == [] and report["n_scores"] == 0
    assert _row(report, "high", 5)["mean_return"] is None
    assert _row(report, "market", 5)["n"] == max(0, n - 6)
    items = independent(frame, ["missing", "score"])
    assert all(i["status"] == "insufficient" and i["delta_r2"] is None for i in items)
    json.dumps([report, items], allow_nan=False)


def test_no_calendar_before_first_quote():
    frame = pd.DataFrame()
    report = evaluate(frame, "score")
    assert report["n_days"] == 0 and report["split_date"] is None
    assert report["events"] == [] and "收盘价" in report["warnings"][0]
    assert independent(frame, ["score"])[0]["status"] == "insufficient"


def test_local_dates_and_noninteger_thresholds_have_inclusive_boundaries():
    frame = _frame(20)
    frame.index = frame.index.tz_localize("Asia/Shanghai").tz_convert("UTC")
    frame["score"] = [90.2, 9.8] * 10
    result = evaluate(frame, "score", horizons=[1], threshold=90.2, split=0.5)
    assert result["events"][0]["date"] == "2001-01-01"
    assert len(result["events"]) == 18
    assert _row(result, "low", 1)["n"] == _row(result, "high", 1)["n"] == 9
    assert [r["n"] for r in result["sensitivity"] if r["threshold"] == 90.2] == [4, 4]


@pytest.mark.parametrize(
    "options",
    [
        {"threshold": 50},
        {"threshold": np.nan},
        {"split": 1},
        {"split": 0},
        {"horizons": []},
        {"horizons": (1.5,)},
        {"min_events": 0},
        {"horizons": [False]},
    ],
)
def test_invalid_parameters_rejected(options):
    with pytest.raises(ValueError):
        evaluate(_frame(), "score", **options)


def test_duplicate_or_unsorted_dates_and_using_close_as_a_score_are_rejected():
    frame = _frame(5)
    with pytest.raises(ValueError):
        independent(frame.iloc[::-1], ["score"])
    with pytest.raises(ValueError):
        evaluate(frame, "close")
    frame.index = [frame.index[0], frame.index[0] + pd.Timedelta(hours=1), *frame.index[2:]]
    with pytest.raises(ValueError):
        evaluate(frame, "score")
