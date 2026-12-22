"""Purely isolated edge cases. All prices and posts are synthetic unit-test fixtures."""

import json
import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from prism import db, settings, update
from prism.factors import (
    add_factors,
    align,
    compose,
    crash_events,
    neighbors,
    opinion_days,
    percentile,
)
from prism.research import Book
from prism.sentiment import aggregate, classify
from prism.sources.valuation import _sessions


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "HOME", tmp_path)
    return settings.settings()


def stamp(d, h="15:15:00"):
    return d + "T" + h + "+08:00"


def quote(series, day, value, release=None):
    return dict(
        day=day,
        value=value,
        source="csindex" if series != "bond10" else "chinabond",
        series=series,
        url="https://example.invalid/",
        code="000300",
        available=release or stamp(day),
        seen=stamp(day),
    )


def inputs(n=420):
    days = [x.isoformat() for x in _sessions() if x.year >= 2021][:n]
    rows = []
    for i, d in enumerate(days):
        rows.extend(
            [
                quote("close", d, 100 + i / 40 + math.sin(i / 8)),
                quote("volume", d, 800 + i % 16),
                quote("turnover", d, 0.25 + (i % 13) / 30),
                quote("breadth", d, 50 + (i % 5)),
                quote("margin_buy", d, 400 + (i % 15)),
                quote("vix", d, 12 + i % 5),
                quote("bond10", d, 2 + (i % 8) * 0.02),
            ]
        )
        if i < len(days) - 1:
            rows.append(quote("pe", d, 11 + i % 19 / 10, stamp(days[i + 1], "09:30:00")))
    return rows, days


def test_percentile_prior_only_with_missing_and_ties():
    seq = pd.Series([1, 2, 2, np.nan, 2, 1, 9, 2])
    x = percentile(seq, 4, 2)
    assert x.isna().tolist()[:4] == [True, True, False, True]
    assert x.iat[2] == 75
    assert x.iat[4] == pytest.approx(200 / 3)
    assert x.iat[5] == 0 and x.iat[6] == 100 and x.iat[7] == 50


def test_prefixes_unchanged_after_future_observations(cfg):
    rows, days = inputs()

    def replay(j):
        data, _, _ = align(rows, stamp(days[j], "23:59:59"), days[0], set(days))
        return compose(add_factors(data, cfg), [], [], cfg, days[: j + 1])

    full = replay(len(days) - 1)
    for i in (43, 160, 207, 311, 418):
        assert_frame_equal(replay(i), full.iloc[: i + 1], check_freq=False)
    assert pd.isna(full.iloc[-1].temperature)
    assert full.iloc[-1].fear >= 0


def test_same_day_yield_pair_only_and_delayed_availability():
    a, b, c, d = "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"
    rows = [quote("close", day, 101) for day in [a, b, c, d]]
    rows.extend(
        [
            quote("pe", a, 20, stamp(b)),
            quote("bond10", a, 2, stamp(c)),
            quote("pe", b, 10, stamp(c)),
            quote("bond10", c, 1),
        ]
    )
    data, proof, pub = align(rows, stamp(d), a)
    assert data.yield_gap.notna().tolist() == [False, False, True, False]
    assert data.yield_gap.iloc[2] == 3
    assert proof["yield_gap"][c]["day"] == a
    assert pub["yield_gap"][a]["available"] == stamp(c)
    assert pub["yield_gap"][a]["bond10"] == 2
    assert "yield_gap" not in align(rows, stamp(b), a)[2]


def test_contemporaneous_data_can_be_displayed_but_not_backfilled():
    days = ["2024-01-04", "2024-01-05", "2024-01-08"]
    rows = [quote("close", d, 100) for d in days]
    rows.extend([quote("bond10", "2024-01-06", 2), quote("pe", days[-1], 15, stamp("2024-01-09"))])
    data, proof, published = align(rows, stamp("2024-01-09"), days[0], set(days))
    assert data.bond10.isna().all() and data.pe.isna().all()
    assert published["pe"][days[-1]]["value"] == 15
    assert "bond10" not in proof


def test_interior_gap_keeps_release_in_correct_slot_and_stops_research(cfg, tmp_path):
    days = ["2024-01-04", "2024-01-05", "2024-01-08"]
    rows = [quote("close", d, 100) for d in days[::2]]
    rows.append(quote("pe", days[0], 13, stamp(days[1], "09:30:00")))
    store = db.Store(tmp_path)
    store.save("quotes", [dict(r, date=r["day"], available_at=r["available"]) for r in rows])
    b = Book(store, "000300", cfg, stamp(days[-1], "21:00:00"))
    assert b.missing_days == [days[1]]
    assert b.history()["close"] == [100, None, 100]
    assert b.latest["pe"] is None and b.latest["change"] is None
    assert b.trace(days[-1])["inputs"]["pe"] is None
    assert b.trace(days[-1])["ranks"]["pe"]["n"] == 1
    assert not b.events and not b.analogs
    with pytest.raises(ValueError, match="缺口"):
        b.test("fear")
    with pytest.raises(ValueError, match="缺口"):
        b.independent()


def test_weights_and_fixed_benchmark_not_contaminated_by_turnover_or_vix(cfg):
    rows, days = inputs()
    data = align(rows, stamp(days[-1]), days[0])[0]
    result = add_factors(data, cfg)
    other = add_factors(data.assign(vix=99.0, turnover=np.nan), cfg)
    assert result.price_core.equals(other.price_core)
    assert result.fear.equals(add_factors(data.assign(vix=np.nan), cfg).fear)
    parts = [k + "_contribution" for k in cfg["fear_weights"]]
    assert result.iloc[-1][parts].sum() == pytest.approx(result.fear.iloc[-1])
    assert result.fear.dropna().between(0, 100).all()
    internal = add_factors(data.assign(margin_buy=np.nan, breadth=np.nan, turnover=np.nan), cfg)
    assert internal.fear_coverage.iloc[-1] == pytest.approx(0.65)
    assert internal.fear.iloc[-1] == pytest.approx(internal.price_core.iloc[-1])
    assert add_factors(data.assign(volume=np.nan, turnover=np.nan), cfg).fear.isna().all()


def test_crash_identification_rebound_and_unfinished():
    values = [100] * 21 + [82, 80, 75, 91, 94, 108, 80, 72]
    x = pd.DataFrame({"close": values}, index=pd.bdate_range("2022-03-01", periods=len(values)))
    recent, past = crash_events(x, {}, 0.2)
    assert recent["open"] and recent["recovery"] is None
    assert past["peak"]["close"] == 100 and past["pre"]["close"] == 100
    assert past["trigger"]["close"] == 80 and past["loss"] == -25
    assert past["recovery"]["close"] == 94
    assert past["peak"]["pe"] is None and recent["low"]["pb"] is None


def test_analogs_mature_and_spaced(cfg):
    rows, days = inputs(700)
    df = add_factors(align(rows, stamp(days[-1]), days[0])[0], cfg)
    sample = neighbors(df)
    idx = sorted(days.index(r["date"]) for r in sample)
    assert 2 <= len(idx) <= 6 and len(days) - 1 - idx[-1] >= 61
    assert min(np.diff(idx)) >= 61
    for r in sample:
        j = days.index(r["date"])
        assert r["returns"]["20"] == pytest.approx(
            (df.close.iloc[j + 21] / df.close.iloc[j + 1] - 1) * 100, abs=0.0001
        )


def test_review_never_becomes_live_because_of_late_verification():
    days = ["2024-01-04", "2024-01-05", "2024-01-08"]
    record = dict(
        verified=True,
        eligible=True,
        direction=2,
        published_at=stamp(days[0]),
        available_at=stamp(days[2]),
    )
    assert not opinion_days([record], days)
    assert opinion_days([record], days, "review") == {days[0]: 100.0}
    weekend = dict(record, published_at=stamp("2024-01-06"))
    assert opinion_days([weekend], days) == {days[-1]: 100.0}


def test_burst_is_signed_and_requires_adjacent_posts():
    days = [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
        "2024-01-08",
        "2024-01-09",
        "2024-01-10",
        "2024-01-11",
    ]
    # Distinct texts override only the duplicate digest, preserving the actual classifier.
    posts = []
    for day, count in zip(days, [2, 2, 2, 5, 1, 0, 9, 9]):
        for j in range(count):
            feature = classify("A股今天我准备追涨")
            feature["digest"] = f"{day}-{j}"
            posts.append(
                dict(
                    platform="xhs",
                    post_id=f"{day}-{j}",
                    author_id=f"{day}-{j}",
                    features=feature,
                    source="xhs",
                    scope="unit",
                    url="",
                    sampling="keyword",
                    published_at=stamp(day),
                    available_at=stamp(day),
                )
            )
    rows = {
        r["date"]: r
        for r in aggregate(posts, days, window=6, min_posts=1, min_days=2)
        if r["platform"] == "xhs"
    }
    assert rows[days[2]]["jump_score"] is None
    assert rows[days[3]]["jump_score"] == 100
    assert rows[days[3]]["new_author_rank"] == 100
    assert rows[days[4]]["jump_score"] < 50
    assert rows[days[6]]["jump_score"] is None
    assert rows[days[7]]["jump_score"] == 50


def test_revisions_store_first_version_and_duplicate_is_noop(tmp_path):
    store = db.Store(tmp_path)
    d = "2024-01-03"
    r = dict(
        code="000300",
        date=d,
        series="close",
        value=3000,
        source="test",
        url="https://example.invalid",
        available_at=stamp(d),
    )
    assert store.save("quotes", [r]) == 1
    assert store.save("quotes", [r]) == 0
    assert store.save("quotes", [dict(r, value=3001)]) == 1
    assert len(store.query("select * from obs")) == 2
    assert store.observations("000300", settings.now().isoformat())[0]["value"] == 3000


def test_scheduler_local_slot_ignores_csv_jobs(tmp_path, cfg, monkeypatch):
    store = db.Store(tmp_path)
    task = update.Updates(store, cfg)
    current = datetime.fromisoformat("2024-01-09T20:36:00+08:00")
    monkeypatch.setattr(db, "now", lambda: current)
    assert task.should_run(current)
    store.finish(store.begin("CSV · social"), 3, 2, [])
    assert task.should_run(current)
    store.finish(store.begin("每日采集"), 3, 0, [])
    assert not task.should_run(current)
    assert not task.should_run(current + timedelta(hours=23))
    assert task.should_run(current + timedelta(days=1))


def test_refresh_lock_source_failure_and_redaction(tmp_path, cfg, monkeypatch):
    store = db.Store(tmp_path)
    task = update.Updates(store, cfg)

    def fail():
        raise RuntimeError("sensitive-credential-must-not-leak")

    row = dict(
        date="2024-01-05",
        code="000300",
        value=100,
        series="close",
        source="test",
        url="https://example.invalid",
        available_at=stamp("2024-01-05"),
    )
    monkeypatch.setattr(
        task,
        "_tasks",
        lambda full: [
            ("failure", "quotes", fail, [()]),
            ("ok", "quotes", lambda: dict(rows=[row]), [()]),
        ],
    )
    task.lock.acquire()
    assert not task.start(background=False)
    task.lock.release()
    assert task.start(background=False)
    job = store.jobs()[0]
    assert job["status"] == "partial" and job["inserted"] == 1 and "sensitive-" not in str(job)
    assert not task.state["running"] and not task.lock.locked()


@pytest.mark.parametrize(
    "override",
    [
        {"update_enabled": 0},
        {"vol_days": 5.5},
        {"social": {"min_platforms": 1}},
        {"valuation_sources": {"pb": "unauthorized"}},
        {"fear_weights": {"momentum": -1}},
        {"social": {"key": "must not escape"}},
        {"drawdown": 0},
        {"alert_level": 0},
        {"benchmark": "unknown"},
        {"social": {"window": 3}},
        {"social": {"min_posts": False}},
    ],
)
def test_settings_refuse_invalid_values_or_secrets(cfg, tmp_path, override):
    (tmp_path / "settings.json").write_text(json.dumps(override), "utf-8")
    with pytest.raises(ValueError):
        settings.settings()


def test_custom_nested_settings_merge_not_replace(cfg, tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"social": {"weights": {"xhs": 3}}}), "utf-8")
    assert settings.settings()["social"]["weights"] == {"xhs": 3, "weibo": 1, "douyin": 1}
