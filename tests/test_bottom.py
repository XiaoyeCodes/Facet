"""Regression checks for the fixed, non-overlapping bottom signal study."""

import json

import numpy as np
import pandas as pd
import pytest

from prism.bottom import HORIZONS, STRATEGIES, report


def _frame(n, start="2024-01-02"):
    return pd.DataFrame(
        {
            "close": 100 + np.arange(n, dtype=float),
            "frenzy": 50.0,
            "pe_rank": 50.0,
            "fear": 50.0,
            "drawdown": -5.0,
        },
        index=pd.bdate_range(start, periods=n),
    )


def _row(result, strategy="ice", period="all", horizon=5):
    return next(
        row
        for row in result["rows"]
        if (row["strategy"], row["period"], row["horizon"])
        == (strategy, period, horizon)
    )


def _date(frame, t):
    return frame.index[t].date().isoformat()


@pytest.mark.parametrize("frame", [pd.DataFrame(), _frame(80)[["close"]]])
def test_empty_coverage_still_has_all_54_rows(frame):
    result = report(frame)
    json.dumps(result, allow_nan=False)
    assert result["start"] is result["end"] is None
    assert result["latest"]["signals"] == []
    assert len(result["rows"]) == 54
    assert {(r["strategy"], r["period"], r["horizon"]) for r in result["rows"]} == {
        (s, p, h)
        for s in STRATEGIES
        for p in ("all", "train", "test")
        for h in HORIZONS
    }
    for row in result["rows"]:
        assert row["n"] == row["raw_n"] == 0
        assert row["events"] == []
        assert row["mean_return"] is row["baseline"] is row["base_thin"] is None


@pytest.mark.parametrize(
    "frenzy,pe,fear,dd,expected",
    [
        (9.9, 19, 19, -21, ["ice", "value", "panic", "deep"]),
        (10, 19, 19, -21, ["value", "panic", "deep"]),
        (19, 20, 20, -20, []),
        (20, 19, 19, -21, []),
        (5, -1, -1, -101, ["ice"]),
        (np.inf, 0, 0, -80, []),
    ],
)
def test_strict_thresholds_and_invalid_factors(frenzy, pe, fear, dd, expected):
    frame = _frame(1)
    frame.loc[frame.index[-1], ["frenzy", "pe_rank", "fear", "drawdown"]] = [
        frenzy,
        pe,
        fear,
        dd,
    ]
    result = report(frame)
    json.dumps(result, allow_nan=False)
    assert result["latest"]["signals"] == expected
    assert all(row["n"] == row["raw_n"] == 0 for row in result["rows"])


def test_turn_uses_most_recent_ice_and_pe_on_first_strict_recovery():
    frame = _frame(13)
    frame.loc[frame.index[:7], "frenzy"] = [7, 12, 9, 20, 19, 20, 21]
    frame.loc[frame.index[6], "pe_rank"] = 19.5
    assert report(frame.iloc[:6])["latest"]["armed_since"] == _date(frame, 2)
    latest = report(frame.iloc[:7])["latest"]
    assert latest["signals"] == ["turn", "combo"]
    assert latest["armed_since"] is None
    result = report(frame)
    for key in ["combo", "turn"]:
        row = _row(result, key)
        assert row["n"] == row["raw_n"] == 1
        event = row["events"][0]
        assert event["date"] == _date(frame, 6)
        assert event["ice_date"] == _date(frame, 2)
        assert event["pe_rank"] == 19.5
    assert _row(result, "value")["n"] == 0


@pytest.mark.parametrize("pe", [20.0, np.nan, 55.0])
def test_turn_consumed_even_without_value_and_reset_on_score_gap(pe):
    frame = _frame(19)
    frame["pe_rank"] = 5.0
    frame.loc[frame.index[1], "pe_rank"] = pe
    frame.loc[frame.index[[0, 7, 8]], "frenzy"] = [9, 5, np.nan]
    result = report(frame)
    assert _row(result, "turn")["raw_n"] == 1
    assert _row(result, "combo")["raw_n"] == 0
    assert result["latest"]["armed_since"] is None


@pytest.mark.parametrize("h", [5, 20, 60])
def test_thin_earliest_per_horizon_with_one_shared_price_and_no_shared_return(h):
    frame = _frame(2 * h + 2)
    frame.loc[frame.index[[0, h - 1, h, h + 1]], "frenzy"] = 7
    row = _row(report(frame), horizon=h)
    assert (row["raw_n"], row["n"]) == (3, 2)
    first, second = row["events"]
    assert first["date"] == _date(frame, 0)
    assert first["entry_date"] == _date(frame, 1)
    assert first["exit_date"] == second["entry_date"] == _date(frame, h + 1)
    assert second["exit_date"] == _date(frame, 2 * h + 1)


def test_missing_future_price_does_not_free_a_position():
    frame = _frame(12)
    frame.loc[frame.index[[0, 2, 5]], "frenzy"] = 7
    frame.loc[frame.index[1], "close"] = np.nan
    row = _row(report(frame))
    assert (row["raw_n"], row["n"]) == (2, 1)
    assert row["events"][0]["date"] == _date(frame, 5)


def test_held_out_calendar_restarts_thinning_but_keeps_prior_signal_history():
    frame = _frame(25, "2023-06-14")
    assert _date(frame, 10) == "2023-06-28"
    # t=4 exits exactly at the cutoff. t=8 overlaps t=10 only in full history.
    frame.loc[frame.index[[4, 8, 10]], "frenzy"] = 8
    frame.loc[frame.index[9], "frenzy"] = 20
    frame.loc[frame.index[10], "pe_rank"] = 4
    result = report(frame)
    assert result["split_date"] == _date(frame, 10)
    assert _row(result, period="train")["raw_n"] == 0
    assert _row(result, period="test")["events"][0]["date"] == _date(frame, 10)
    assert [e["date"] for e in _row(result)["events"]] == [
        _date(frame, 4),
        _date(frame, 10),
    ]
    frame.loc[frame.index[4], "frenzy"] = 50
    result = report(frame)
    assert _row(result)["n"] == _row(result, period="test")["n"] == 1
    assert _row(result)["events"][0]["date"] == _date(frame, 8)
    frame.loc[frame.index[10], "frenzy"] = 21
    combo = _row(report(frame), "combo", "test")["events"][0]
    assert combo["ice_date"] == _date(frame, 8)
    assert combo["date"] == _date(frame, 10)


def test_next_close_return_path_drawdown_and_zero_is_not_a_win():
    frame = _frame(17)
    frame["close"] = [
        150,
        100,
        120,
        90,
        110,
        115,
        110,
        105,
        109,
        110,
        110,
        110,
        103,
        100,
        99,
        97,
        99,
    ]
    frame["frenzy"] = 8.0
    row = _row(report(frame))
    assert row["mean_return"] == pytest.approx(0)
    assert row["median_return"] == pytest.approx(0)
    assert row["win_rate"] == pytest.approx(100 / 3)
    assert row["worst_return"] == pytest.approx(-10)
    assert row["worst_drawdown"] == pytest.approx(-25)
    assert row["mean_drawdown"] == pytest.approx(
        (-25 - 5 / 110 * 100 - 13 / 110 * 100) / 3
    )
    assert row["events"][0]["return_pct"] == pytest.approx(10)


def test_baselines_use_scored_sessions_without_compressing_the_calendar():
    frame = _frame(16)
    frame["frenzy"] = np.nan
    frame.loc[frame.index[[2, 3, 6, 7, 9]], "frenzy"] = [12, 8, 50, 60, 6]
    result = report(frame)
    assert result["start"] == _date(frame, 2)
    assert result["end"] == result["asof"] == _date(frame, 15)
    assert result["latest"]["frenzy"] is None
    row = _row(result)
    assert row["baseline"] == pytest.approx(
        np.mean([500 / (101 + t) for t in [2, 3, 6, 7, 9]])
    )
    assert row["base_thin"] == pytest.approx(np.mean([500 / 103, 500 / 108]))
    assert row["mean_return"] == pytest.approx(np.mean([500 / 104, 500 / 110]))
    assert row["excess_return"] == pytest.approx(row["mean_return"] - row["baseline"])
    assert row["events"][0]["exit_date"] == _date(frame, 9)


def test_holdout_cannot_change_train_rows_or_split():
    frame = _frame(260, "2023-01-02")
    frame["frenzy"] = np.arange(len(frame)) % 31
    frame["pe_rank"] = 5.0
    early = report(frame[frame.index < "2023-06-28"])
    frame.loc["2023-06-28":, ["frenzy", "close"]] = [0.0, 1000.0]
    late = report(frame)
    assert early["split_date"] == late["split_date"]
    assert [r for r in early["rows"] if r["period"] == "train"] == [
        r for r in late["rows"] if r["period"] == "train"
    ]
    assert [r for r in early["grid"]["rows"] if r["period"] == "train"] == [
        r for r in late["grid"]["rows"] if r["period"] == "train"
    ]


def _pairs(result, horizon=5, period="all"):
    return {
        r["pair"]: r
        for r in result["grid"]["rows"]
        if r["period"] == period and r["horizon"] == horizon
    }


@pytest.mark.parametrize("low", [10, 15, 20])
@pytest.mark.parametrize("cap", [20, 30, 40])
def test_grid_strict_thresholds_and_current_signal(low, cap):
    frame = _frame(25)
    frame["pe_rank"] = cap - 0.1
    frame.loc[frame.index[[0, 6, 12, 13, 14]], "frenzy"] = [
        low,
        low - 0.1,
        low - 0.1,
        20,
        20.1,
    ]
    frame.loc[frame.index[7], "pe_rank"] = cap
    pair = f"{low}-{cap}"
    current = report(frame.iloc[:15])
    assert next(x for x in current["grid"]["latest"] if x["pair"] == pair)["hit"]
    assert _pairs(current)[pair]["raw_n"] == 0
    row = _pairs(report(frame))[pair]
    assert row["n"] == row["raw_n"] == row["wins"] == 1
    assert row["events"][0]["ice_date"] == _date(frame, 12)
    assert row["events"][0]["date"] == _date(frame, 14)
    assert row["years"] == 1 and row["ex_best"] is None


def test_relaxed_signal_can_replace_an_original_trade():
    frame = _frame(20)
    frame["pe_rank"] = 10.0
    frame.loc[frame.index[[0, 2, 5]], "frenzy"] = [14, 8, 9]
    result = report(frame)
    original = _row(result, "combo")
    pairs = _pairs(result)
    for key in original:
        assert original[key] == pairs["10-20"][key]
    row = pairs["15-30"]
    assert (row["raw_n"], row["n"]) == (3, 2)
    assert row["dropped_n"] == 1 and row["added_n"] == 2
    assert [e["date"] for e in row["events"]] == [_date(frame, 1), _date(frame, 6)]
    assert row["added_mean"] == pytest.approx(row["mean_return"])
    assert row["ex_best"] == pytest.approx(row["worst_return"])
    assert row["events"][0]["exit_date"] == row["events"][1]["entry_date"]


def test_grid_missing_data_reset_and_consumption():
    frame = _frame(24)
    frame["pe_rank"] = 19.0
    frame.loc[frame.index[[0, 1, 6]], "frenzy"] = [5, np.nan, 9]
    frame.loc[frame.index[7], "pe_rank"] = np.nan
    result = report(frame)
    assert len(result["grid"]["rows"]) == 81
    assert all(r["raw_n"] == r["n"] == 0 for r in result["grid"]["rows"])
    assert all(
        x["armed_since"] is None and not x["hit"] for x in result["grid"]["latest"]
    )


def test_grid_uses_pre_split_history_and_purges_unfinished_trades():
    frame = _frame(55, "2023-06-01")
    frame["pe_rank"] = 25
    cut = frame.index.get_loc("2023-06-28")
    frame.loc[frame.index[[cut - 4, cut - 1]], "frenzy"] = [11, 14]
    result = report(frame)
    assert _pairs(result, period="train")["15-30"]["n"] == 0
    entry = _pairs(result, period="test")["15-30"]["events"][0]
    assert entry["date"] == "2023-06-28"
    assert entry["ice_date"] == "2023-06-27"
    assert _pairs(result, period="all")["15-30"]["events"][0]["date"] < entry["date"]
