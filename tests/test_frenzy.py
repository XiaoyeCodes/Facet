"""离线构造日历和输入，检验时间对齐、行情修订和缺口。"""

import json

import numpy as np
import pandas as pd
import pytest

from prism.db import Store
from prism.frenzy import LAUNCH, calculate, detail
from prism.research import Book
from prism.settings import settings


def _stamp(day, at="20:35"):
    return f"{day}T{at}:00+08:00"


@pytest.fixture
def market(tmp_path):
    db = Store(tmp_path)
    # Artificial trading sessions, with an explicit break across a weekend.
    days = pd.bdate_range(LAUNCH, periods=410).strftime("%Y-%m-%d").tolist()
    rows = []
    for i, day in enumerate(days):
        for code, field, value in (
            ("ALL", "margin_buy", 10),
            ("000001", "amount", 100),
            ("000300", "amount", 300),
            ("000852", "amount", 100),
            ("000300", "close", 200),
            ("000852", "close", 100),
        ):
            margin = code == "ALL"
            available = (
                _stamp(days[i + 1], "09:30")
                if margin and i + 1 < len(days)
                else _stamp(day, "15:15")
            )
            rows.append(
                {
                    "code": code,
                    "series": field,
                    "value": value,
                    "date": day,
                    "available_at": available,
                    "source": "sse_margin" if margin else "csindex",
                    "url": "https://example.org/",
                }
            )
    db.save("quotes", rows)
    return db, days


def test_dashboard_and_backtest_use_same_clock(market, monkeypatch):
    db, days = market
    monkeypatch.setattr("prism.research._sessions", lambda: pd.to_datetime(days).date)
    cfg = settings()
    for code in ("000300", "000852"):
        book = Book(db, code, cfg, _stamp(days[-1]))
        report = book.dashboard()["frenzy"]
        assert report["detail"]["score"] == book.latest["frenzy"] == 50
        assert report["summary"]["start"] == days[140]
        events = book.test("frenzy", 80, 0.7)
        extra = next(r for r in book.independent(20, split=0.7) if r["signal"] == "frenzy")
        assert extra["split_date"] == events["split_date"] == report["summary"]["split_date"]
        assert book.history(1)["frenzy"] == [50]


def test_public_launch_warmup_midrank_and_cap(market):
    db, days = market
    before = "2014-10-16"
    with db.connect() as c:
        c.execute(
            """INSERT INTO obs (code,series,day,value,source,url,available,seen)
                SELECT code,series,?,value,source,url,?,seen FROM obs WHERE day=?""",
            (before, _stamp(LAUNCH), days[0]),
        )
    f = calculate(db, [before, *days], _stamp(days[-1]))
    assert f.loc[before].isna().all()
    assert f.frenzy_share.first_valid_index() == pd.Timestamp(days[4])
    assert f.frenzy_margin.first_valid_index() == pd.Timestamp(days[5])
    assert f.frenzy_spread.first_valid_index() == pd.Timestamp(days[20])
    assert f.frenzy.first_valid_index() == pd.Timestamp(days[140])
    assert f.frenzy.dropna().eq(50).all()
    early = detail(f, days[139])
    assert early["score"] is None and early["reason"]
    assert early["components"][2]["n"] == 119
    assert all(c["contribution"] is None for c in early["components"])
    result = detail(f, days[-1])
    assert result["score"] == 50 and not result["reason"]
    for c in result["components"]:
        assert c["less"] == 0 and c["equal"] == c["n"] == 252
        assert c["rank"] == 50 and c["to_date"] == days[-2]
        assert c["from_date"] == days[-253]
    json.dumps([result, early], allow_nan=False)


def test_fixed_timing_equal_weights_and_windows(market):
    db, days = market
    day = days[-1]
    with db.connect() as c:
        c.execute("UPDATE obs SET value=20 WHERE day=? AND code='ALL'", (days[-2],))
        c.execute("UPDATE obs SET value=99 WHERE day=? AND code='ALL'", (day,))
        c.execute("UPDATE obs SET value=50 WHERE day=? AND code='000001'", (days[-3],))
        c.execute(
            "UPDATE obs SET value=300 WHERE day=? AND code='000852' AND series='amount'", (day,)
        )
        c.execute(
            "UPDATE obs SET value=210 WHERE day=? AND code='000300' AND series='close'", (day,)
        )
    f = calculate(db, days, _stamp(day))
    last = f.iloc[-1]
    assert last.frenzy_margin == 14  # (20 + 20 + 10 + 10 + 10)/5, never 99
    assert last.frenzy_share == 30  # (50 + 25 + 25 + 25 + 25)/5
    assert last.frenzy_spread == pytest.approx(-5)
    assert last.frenzy == pytest.approx((100 + 100 + 0) / 3)
    items = detail(f, day)["components"]
    assert [(p["raw_from"], p["raw_to"]) for p in items] == [
        (days[-6], days[-2]),
        (days[-5], day),
        (days[-21], day),
    ]


def test_late_financing_does_not_change_prior_scores(market):
    db, days = market
    with db.connect() as c:
        c.execute(
            "UPDATE obs SET available=?, value=20 WHERE day=? AND code='ALL'",
            (_stamp(days[202], "16:30"), days[200]),
        )
    first = calculate(db, days, _stamp(days[202], "16:29"))
    assert first.frenzy.iloc[200] == 50
    assert first.frenzy.iloc[201:].isna().all()
    final = calculate(db, days, _stamp(days[-1]))
    pd.testing.assert_frame_equal(first.iloc[:202], final.iloc[:202])
    assert final.frenzy_margin.iloc[202] == 12
    assert final.frenzy_margin.iloc[205] == 12
    assert final.frenzy_margin.iloc[206] == 10
    assert final.frenzy.iloc[202] == pytest.approx((100 + 50 + 50) / 3)
    assert np.isnan(final.frenzy.iloc[201])
    assert detail(final, days[202])["components"][0]["n"] == 196


def test_late_price_is_not_backfilled_and_stays_in_its_own_slot(market):
    db, days = market
    with db.connect() as c:
        c.execute(
            """UPDATE obs SET available=?,value=120
               WHERE day=? AND code='000852' AND series='close'""",
            (_stamp(days[205], "15:35"), days[200]),
        )
    f = calculate(db, days, _stamp(days[-1]))
    assert f.frenzy_spread.iloc[200:205].isna().all()
    assert f.frenzy_spread.iloc[205] == 0
    assert f.frenzy_spread.iloc[220] == pytest.approx(100 * (100 / 120 - 1))
    assert f.frenzy_spread.iloc[225] == 0


def test_corrections_imports_and_unrelated_codes_ignored(market):
    db, days = market
    before = calculate(db, days, _stamp(days[-1]))
    with db.connect() as c:
        for code, source in (("000852", "csindex"), ("000852", "import"), ("000905", "csindex")):
            c.execute(
                """INSERT INTO obs(code,series,day,value,source,url,available,seen)
                   VALUES(?, 'amount', ?, 1000000, ?, 'https://example.org/', ?, ?)""",
                (code, days[-5], source, _stamp(days[-3]), _stamp(days[-3])),
            )
    pd.testing.assert_frame_equal(before, calculate(db, days, _stamp(days[-1])))


@pytest.mark.parametrize(
    "code,series,part,offset,width",
    [
        ("ALL", "margin_buy", "margin", 1, 5),
        ("000001", "amount", "margin", 1, 5),
        ("000300", "amount", "share", 0, 5),
        ("000852", "amount", "share", 0, 5),
        ("000300", "close", "spread", 0, 21),
        ("000852", "close", "spread", 0, 21),
    ],
)
def test_missing_slot_never_renormalizes(market, code, series, part, offset, width):
    db, days = market
    with db.connect() as c:
        c.execute("DELETE FROM obs WHERE code=? AND series=? AND day=?", (code, series, days[300]))
    f = calculate(db, days, _stamp(days[-1]))
    start = 300 + offset
    assert np.isnan(f["frenzy_" + part].iloc[start])
    assert f.frenzy.iloc[start - 1] == f.frenzy.iloc[start + width] == 50
    assert f.frenzy.iloc[start : start + width].isna().all()
    row = detail(f, days[start])
    assert row["score"] is None and row["reason"]
    assert [c["key"] for c in row["components"] if c["reason"]] == [part]
    json.dumps(row, allow_nan=False)


def test_intraday_cutoff_and_empty_calendar(market):
    db, days = market
    f = calculate(db, days, _stamp(days[-1], "15:14"))
    assert np.isnan(f.frenzy.iloc[-1]) and f.frenzy.iloc[-2] == 50
    assert f.frenzy_margin.iloc[-1] == 10
    assert calculate(db, days, _stamp(days[-1], "15:15")).frenzy.iloc[-1] == 50
    empty = calculate(db, [], _stamp(days[-1]))
    assert empty.empty and len(detail(empty, days[-1])["components"]) == 3
    with pytest.raises(ValueError):
        calculate(db, [days[0], days[0]], _stamp(days[-1]))
