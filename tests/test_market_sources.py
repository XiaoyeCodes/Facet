"""离线构造交易所、日报和 VIX 响应，不触及网络或真实库。"""

import json
from datetime import date, datetime, timedelta
from unittest.mock import Mock

import pytest
import requests

from prism.sources import market as m

NOW = datetime.fromisoformat("2026-12-22T15:30:00+08:00")
DAY = date(2026, 12, 21)
FIRST = """
公司家数 300
日成交量 (万手) 9,123 上涨家数 156
日成交额 (亿元) 4,000 下跌家数 137
日换手率 0.51% 平盘家数 7
沪深300指数(2026年12月21日)
"""
TABLE = """指数代码 指数简称 今日涨跌 1周涨跌 1月涨跌 3月涨跌 1年涨跌 YTD涨跌 换手率
000300 沪深300 99 2004 0.1% -1.50% 0.20% 1.0% 2.0% 8.7% 0.51%
000905 中证500 20 1000 0.9% -1.55% 1.20% 1.0% 2.0% 7.0% 1.25%
000852 中证1000 111 111 2.5% 1.75% -1.20% 1.0% 2.0% 9.2% 2.20%"""
VIX = b"DATE,OPEN,HIGH,LOW,CLOSE\n07/23/2026,1,2,3,15.1\n12/21/2026,1,2,3,18.2\n"


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    m._daily_report.cache_clear()
    m._calendar_month.cache_clear()
    monkeypatch.setattr(m, "_now", lambda: NOW)
    monkeypatch.setattr(m, "_get", Mock(side_effect=AssertionError("测试禁止外网")))
    yield
    m._daily_report.cache_clear()
    m._calendar_month.cache_clear()


def test_vix_us_date_dst_and_winter(monkeypatch):
    monkeypatch.setattr(m, "_get", lambda url: (VIX, "Tue, 22 Dec 2026 02:11:04 GMT"))
    rows = m._vix(date(2026, 7, 23), DAY, NOW, [])
    assert [r["date"] for r in rows] == ["2026-07-23", "2026-12-21"]
    assert [r["available_at"] for r in rows] == [
        "2026-07-24T11:00:00+08:00",
        "2026-12-22T12:00:00+08:00",
    ]
    assert all(r["code"] == "ALL" and r["source"] == "cboe" for r in rows)
    assert m._vix(DAY, DAY, NOW.replace(hour=11, minute=59), []) == []


def test_delayed_file_does_not_delay_older_vix_rows(monkeypatch):
    monkeypatch.setattr(m, "_get", lambda url: (VIX, "Tue, 22 Dec 2026 06:50:00 GMT"))
    rows = m._vix(date(2026, 7, 23), DAY, NOW, [])
    assert rows[-1]["available_at"] == "2026-12-22T14:50:00+08:00"
    assert m._vix(date(2026, 7, 23), date(2026, 8, 1), NOW, [])[0] == rows[0]


def test_non_regular_vix_observation_waits_for_next_us_session(monkeypatch):
    raw = b"DATE,CLOSE\n06/18/2024,17.1\n06/19/2024,18.1\n06/20/2024,17.9\n"
    monkeypatch.setattr(m, "_get", lambda url: (raw, None))
    begin, end = date(2024, 6, 18), date(2024, 6, 20)
    rows = m._vix(begin, end, NOW, [])
    assert [r["date"] for r in rows] == ["2024-06-18", "2024-06-19", "2024-06-20"]
    assert rows[1]["available_at"] == rows[2]["available_at"] == "2024-06-21T11:00:00+08:00"
    assert m._vix(begin, end, datetime.fromisoformat("2024-06-20T23:59:59+08:00"), []) == rows[:1]


def test_vix_invalid_values_are_not_treated_as_zero(monkeypatch):
    raw = VIX + b"12/16/2026,0,0,0,NaN\n12/17/2026,0,0,0,-1\n12/18/2026,0,0,0,\n"
    monkeypatch.setattr(m, "_get", lambda url: (raw, None))
    warnings = []
    assert len(m._vix(date(2026, 12, 16), DAY, NOW, warnings)) == 1
    assert "3行" in warnings[0]


def test_vix_backfilled_prelaunch_values_are_excluded(monkeypatch):
    raw = b"DATE,CLOSE\n09/19/2003,14.5\n09/22/2003,14.8\n"
    monkeypatch.setattr(m, "_get", lambda url: (raw, "bad HTTP timestamp"))
    warnings = []
    rows = m._vix(date(2003, 9, 19), date(2003, 9, 22), NOW, warnings)
    assert [r["date"] for r in rows] == ["2003-09-22"]
    assert "回算" in warnings[0]


def test_margin_next_session_holiday_and_units(monkeypatch):
    data = [
        {"opDate": "20261008", "rzmre": 1, "rzye": 777777},
        {"opDate": "20260930", "rzmre": 123456789, "rzye": 888888},
    ]

    def get(url, referer=None):
        if url == m._SSE:
            return b"page", None
        assert referer == m._SSE and "tabType=&" in url and "pageHelp.pageSize=2000" in url
        return json.dumps({"pageHelp": {"total": 2}, "result": data}).encode(), None

    monkeypatch.setattr(m, "_get", get)
    day = date(2026, 9, 30)
    rows = m._margin(day, day, NOW, [])
    assert len(rows) == 1 and rows[0]["value"] == 123456789
    assert rows[0]["available_at"] == "2026-10-08T09:30:00+08:00"


def test_margin_truncated_batch_and_individual_securities_rejected(monkeypatch):
    item = {"stockCode": "510XXX", "opDate": "20261221", "rzmre": 10}
    data = {"pageHelp": {"total": 2}, "result": [item]}
    monkeypatch.setattr(m, "_get", lambda *args, **kwargs: (json.dumps(data).encode(), None))
    with pytest.raises(ValueError, match="截断"):
        m._margin_period(DAY, DAY)
    data["pageHelp"]["total"] = 1
    with pytest.raises(ValueError, match="汇总"):
        m._margin_period(DAY, DAY)


def test_latest_margin_uses_confirmed_day_or_observation(monkeypatch):
    monkeypatch.setattr(m, "_get", lambda url: (b"", None))
    monkeypatch.setattr(m, "_margin_period", lambda a, b: {DAY: 1000.0})
    monkeypatch.setattr(m, "_sessions", lambda *args: [NOW.date()])
    assert m._margin(DAY, DAY, NOW.replace(hour=8), []) == []
    assert m._margin(DAY, DAY, NOW, [])[0]["available_at"].endswith("09:30:00+08:00")
    monkeypatch.setattr(m, "_sessions", Mock(side_effect=requests.Timeout()))
    warnings = []
    assert m._margin(DAY, DAY, NOW, warnings)[0]["available_at"] == NOW.isoformat()
    assert warnings


def test_calendar_retries_only_transient_network_errors(monkeypatch):
    get_month = Mock(side_effect=[requests.ConnectionError(), (DAY,)])
    pause = Mock()
    monkeypatch.setattr(m, "_calendar_month", get_month)
    monkeypatch.setattr(m, "sleep", pause)
    assert m._sessions(DAY, DAY, NOW.date()) == [DAY]
    pause.assert_called_once_with(1)
    get_month.side_effect = requests.exceptions.SSLError()
    with pytest.raises(requests.exceptions.SSLError):
        m._sessions(DAY, DAY, NOW.date())
    assert get_month.call_count == 3


def test_calendar_rejects_partial_or_forged_month(monkeypatch):
    entries = [
        {"jyrq": f"2026-12-{i:02d}", "jybz": "1" if date(2026, 12, i).weekday() < 5 else "0"}
        for i in range(1, 32)
    ]
    monkeypatch.setattr(m, "_get", lambda url: (json.dumps({"data": entries}).encode(), None))
    assert m._sessions(date(2026, 12, 18), DAY, NOW.date()) == [date(2026, 12, 18), DAY]
    entries.pop()
    m._calendar_month.cache_clear()
    with pytest.raises(ValueError):
        m._sessions(date(2026, 12, 18), DAY, NOW.date())


def test_breadth_denominator_includes_flat_and_table_is_checked():
    values, issues = m._parse_tables(DAY, FIRST, TABLE)
    assert not issues
    assert values == {"000300": 0.51, "breadth": 52.0, "000905": 1.25, "000852": 2.20}
    bad, issues = m._parse_tables(DAY, FIRST.replace("平盘家数 7", "平盘家数 9"), TABLE)
    assert "breadth" not in bad and bad["000300"] == 0.51 and issues
    bad, _ = m._parse_tables(DAY, FIRST, TABLE.replace("0.51%", "0.52%").replace(" 2.20%", ""))
    assert "000300" not in bad and "000852" not in bad
    assert bad["breadth"] == 52.0
    with pytest.raises(ValueError):
        m._parse_tables(DAY - timedelta(days=1), FIRST, TABLE)


def test_pdf_is_shared_and_only_yields_own_indices(monkeypatch):
    get = Mock(return_value=(b"%PDF-offline", "Tue, 22 Dec 2026 04:25:12 GMT"))
    reader = Mock()
    reader.pages = [Mock(), Mock(), Mock()]
    for page, text in zip(reader.pages, (FIRST, TABLE, "")):
        page.extract_text.return_value = text
    monkeypatch.setattr(m, "_get", get)
    monkeypatch.setattr(m, "PdfReader", Mock(return_value=reader))
    monkeypatch.setattr(m, "_sessions", lambda *args: [DAY])
    result = [m.fetch(code, "2026-12-21", "2026-12-22") for code in ("000300", "000905", "000852")]
    get.assert_called_once_with(m._CSI.format(DAY))
    assert [len(d["rows"]) for d in result] == [2, 1, 1]
    assert all(row["available_at"] == "2026-12-22T12:25:12+08:00" for d in result for row in d["rows"])
    assert result[1]["rows"][0]["value"] == 1.25 and result[2]["rows"][0]["value"] == 2.2
    assert not m.fetch("000300", "2026-12-22", "2026-12-22")["rows"]
    assert not m.fetch("000001", "2026-12-21", "2026-12-22")["rows"]


def test_missing_report_does_not_copy_neighbor(monkeypatch):
    prev = DAY - timedelta(days=3)
    monkeypatch.setattr(m, "_sessions", lambda *args: [prev, DAY])
    reader = Mock(side_effect=[requests.Timeout(), ({"000905": 0.71}, m._open(prev + m._DAY), [])])
    monkeypatch.setattr(m, "_daily_report", reader)
    result = m.fetch("000905", "2026-12-18", "2026-12-21")
    assert [r["date"] for r in result["rows"]] == ["2026-12-18"]
    assert result["warnings"] and "2026-12-21" in result["warnings"][0]


def test_404_is_shared_without_filling_missing_values(monkeypatch):
    response = requests.Response()
    response.status_code = 404
    get = Mock(side_effect=requests.HTTPError(response=response))
    monkeypatch.setattr(m, "_get", get)
    monkeypatch.setattr(m, "_sessions", lambda *args: [DAY])
    for code in ("000300", "000905", "000852"):
        result = m.fetch(code, "2026-12-21", "2026-12-22")
        assert result["rows"] == []
        assert "HTTP 404" in result["warnings"][0]
    get.assert_called_once()


def test_429_stops_other_dates(monkeypatch):
    response = requests.Response()
    response.status_code = 429
    get = Mock(side_effect=requests.HTTPError(response=response))
    monkeypatch.setattr(m, "_get", get)
    monkeypatch.setattr(m, "_sessions", lambda *args: [DAY - timedelta(days=3), DAY])
    result = m.fetch("000300", "2026-12-18", "2026-12-22")
    assert not result["rows"] and "429" in result["warnings"][0]
    get.assert_called_once()


def test_partial_source_failure_and_idempotence(monkeypatch):
    def service(url, referer=None):
        if url == m._VIX:
            return VIX, None
        raise requests.Timeout()

    monkeypatch.setattr(m, "_get", service)
    a = m.fetch("ALL", "2026-12-21", "2026-12-21")
    b = m.fetch("ALL", "2026-12-21", "2026-12-21")
    assert a == b
    assert len(a["rows"]) == 1 and a["rows"][0]["series"] == "vix"
    assert "请求超时" in a["warnings"][0]
    with pytest.raises(ValueError):
        m.fetch("ALL", "2026-12-22", "2026-12-21")
