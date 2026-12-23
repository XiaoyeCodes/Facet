"""中证接口离线测试。自造记录仅存在于测试内，不写入行情库。"""

import json
from datetime import date, datetime
from unittest.mock import Mock

import pytest
import requests

from prism.sources import valuation as source


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(source, "HOME", tmp_path)
    monkeypatch.setattr(source, "sleep", Mock())
    monkeypatch.setattr(source, "_calendar_month", Mock(return_value=()))
    monkeypatch.setattr(source, "_now", lambda: datetime.fromisoformat("2026-12-22T16:00:00+08:00"))
    monkeypatch.setattr(source.requests, "get", Mock(side_effect=AssertionError("意外联网")))
    monkeypatch.setattr(
        source.requests.Session, "request", Mock(side_effect=AssertionError("意外联网"))
    )
    read_cache = source._sessions
    read_cache.cache_clear()
    source._month_for_update.cache_clear()
    yield
    read_cache.cache_clear()
    source._month_for_update.cache_clear()


def quote(day, **fields):
    return dict(
        {
            "indexCode": "000300",
            "tradeDate": day,
            "close": 3500,
            "tradingVol": 45678900,
            "tradingValue": 2.67,
            "peg": 12.1,
        },
        **fields,
    )


def snapshot(day, **fields):
    record = dict(
        {
            "tradeDate": day,
            "indexName": "沪深300",
            "pe": 19.1,
            "peg": 12.1,
            "pb": 1.8,
            "pegLastYear": 11.2,
            "pbLastYear": 1.24,
        },
        **fields,
    )
    return {"tradeDate": day, "indexValuations": [record]}


def mock_data(monkeypatch, history, pb):
    def read(url, params=None):
        data = history if url == source._HISTORY else pb
        if isinstance(data, BaseException):
            raise data
        return data

    monkeypatch.setattr(source, "_data", read)


def series(data, kind):
    return [v for v in data["rows"] if v["series"] == kind]


def test_exact_units_holiday_and_rolling_not_static(monkeypatch):
    q = quote("20240930")
    mock_data(monkeypatch, [q, q, quote("20241001"), quote("20241008")], snapshot("20240930"))
    a = source.fetch("000300", "2024-09-30", "2024-10-07")
    assert a == source.fetch("000300", "2024-09-30", "2024-10-07")
    assert not a["warnings"]
    assert len(a["rows"]) == 5
    assert {v["date"] for v in a["rows"]} == {"2024-09-30"}
    assert {v["series"]: v["value"] for v in a["rows"]} == {
        "close": 3500,
        "volume": 45678900,
        "amount": 267000000,
        "pe": 12.1,
        "pb": 1.8,
    }
    assert series(a, "amount")[0]["available_at"] == "2024-09-30T15:15:00+08:00"
    for kind in ("pe", "pb"):
        assert series(a, kind)[0]["available_at"] == "2024-10-08T09:30:00+08:00"
    assert all(v["source"] == "csindex" and v["url"] == source.SOURCES[0]["url"] for v in a["rows"])


def test_filters_holiday_zero_amount_duplicate_header_and_conflicts(monkeypatch):
    quotes = [
        quote("20180615"),
        quote("20180618"),
        quote("20180619"),
        quote("20180620", tradingVol=0),
        quote("20180621", tradingValue=0),
        quote("20180622", close=3201),
        quote("20180622", close=3202),
        quote("20180625", peg=None, close=3100),
        quote("20180626", indexCode="000001"),
    ]
    mock_data(monkeypatch, quotes[::-1], snapshot("20261221"))
    a = source.fetch("000300", "2018-06-15", "2018-06-26")
    assert [v["date"] for v in series(a, "close")] == ["2018-06-19", "2018-06-25"]
    assert [v["date"] for v in series(a, "pe")] == ["2018-06-19"]
    assert not series(a, "pb")
    assert any("冲突" in w for w in a["warnings"])
    assert any("补值" in w for w in a["warnings"])


def test_bad_volume_does_not_create_a_price_gap(monkeypatch):
    mock_data(monkeypatch, [quote("20050722", tradingVol=-122, peg=None)], snapshot("20261221"))
    a = source.fetch("000300", "2005-07-22", "2005-07-22")
    assert {v["series"] for v in a["rows"]} == {"close", "amount"}
    assert "成交量" in a["warnings"][0]


def test_ignored_pe_and_missing_amount_are_not_filled(monkeypatch):
    mock_data(
        monkeypatch, [quote("20231013", peg="NaN", tradingValue="Infinity")], snapshot("20261221")
    )
    a = source.fetch("000300", "2023-10-13", "2023-10-13")
    assert {v["series"] for v in a["rows"]} == {"close", "volume"}
    assert "成交额" in a["warnings"][0]


def test_price_backfill_not_visible_before_launch(monkeypatch):
    mock_data(monkeypatch, [quote("20050104")], snapshot("20261221"))
    a = source.fetch("000300", "2005-01-01", "2005-01-04")
    assert {v["series"] for v in a["rows"]} == {"close", "volume", "amount"}
    assert all(v["available_at"] == "2005-04-08T15:15:00+08:00" for v in a["rows"])


def test_year_end_pb_is_not_backdated(monkeypatch):
    quotes = [quote("20251231", peg=11.2), quote("20261221")]
    mock_data(monkeypatch, quotes, snapshot("20261221"))
    a = source.fetch("000300", "2025-12-31", "2026-12-22")
    pb = series(a, "pb")
    assert [v["date"] for v in pb] == ["2025-12-31", "2026-12-21"]
    assert pb[0]["available_at"] == pb[1]["available_at"] == "2026-12-22T09:30:00+08:00"
    mock_data(monkeypatch, quotes, snapshot("20261221", pegLastYear=11.8))
    b = source.fetch("000300", "2025-12-31", "2026-12-22")
    assert len(series(b, "pb")) == 1


@pytest.mark.parametrize(
    "broken",
    [
        snapshot("20261221", indexName="中证500"),
        snapshot("20261221", peg=123),
        snapshot("20261221", pb=0),
        requests.Timeout("offline"),
        {"tradeDate": "20261221", "indexValuations": []},
    ],
)
def test_snapshot_outage_or_mismatch_keeps_market(monkeypatch, broken):
    mock_data(monkeypatch, [quote("20261221")], broken)
    a = source.fetch("000300", "2026-12-21", "2026-12-21")
    assert not series(a, "pb")
    assert len(a["rows"]) == 4 and a["warnings"]


def test_quote_outage_keeps_independent_snapshot(monkeypatch):
    mock_data(monkeypatch, requests.Timeout("offline"), snapshot("20261221"))
    a = source.fetch("000300", "2026-12-21", "2026-12-21")
    assert len(a["rows"]) == 1 and a["rows"][0]["series"] == "pb"
    assert "请求超时" in a["warnings"][0]


def test_delayed_quote_is_reported_without_forward_fill(monkeypatch):
    mock_data(monkeypatch, [quote("20261221")], snapshot("20261221"))
    result = source.fetch("000300", "2026-12-18", "2026-12-22")
    assert {row["date"] for row in result["rows"]} == {"2026-12-21"}
    assert any("2026-12-21" in w and "2026-12-22" in w for w in result["warnings"])


def test_warnings_report_status_without_provider_details(monkeypatch):
    response = Mock(status_code=403)
    mock_data(
        monkeypatch,
        requests.HTTPError("private URL", response=response),
        requests.ConnectionError("private response"),
    )
    a = source.fetch("000300", "2026-12-21", "2026-12-21")
    assert not a["rows"]
    assert "HTTP 403" in a["warnings"][0]
    assert "private" not in str(a["warnings"])


def test_pdf_layout_validation_and_actual_upload_date(monkeypatch):
    layout = "  2026年11月30日\n指数代码    000852\n   滚动市盈率    23.01\n  3年年化  31.1%   市净率  1.80\n"
    assert source._read_sheet("000852", layout) == (date(2026, 11, 30), 23.01, 1.8)
    for invalid in (layout.replace("000852", "000905"), layout.replace("1.80", "1.803年年化")):
        with pytest.raises(ValueError):
            source._read_sheet("000852", invalid)
    mock_data(monkeypatch, [quote("20261130", indexCode="000852", peg=23.01)], None)
    page = Mock()
    page.extract_text.return_value = layout
    reader = Mock(return_value=Mock(pages=[page]))
    response = Mock(content=b"", headers={"Last-Modified": "Wed, 02 Dec 2026 08:20:17 GMT"})
    monkeypatch.setattr(source, "PdfReader", reader)
    monkeypatch.setattr(source, "_download", lambda url: response)
    a = source.fetch("000852", "2026-11-30", "2026-12-22")
    assert series(a, "pb")[0]["available_at"] == "2026-12-02T16:20:17+08:00"
    page.extract_text.assert_called_once_with(extraction_mode="layout")
    response.headers = {}
    b = source.fetch("000852", "2026-11-30", "2026-12-22")
    assert series(b, "pb")[0]["available_at"] == source._now().isoformat()
    response.headers = {"Last-Modified": "bad"}
    assert source.fetch("000852", "2026-11-30", "2026-12-22") == b


def test_no_intraday_or_weekend_fetch(monkeypatch):
    monkeypatch.setattr(source, "_now", lambda: datetime.fromisoformat("2026-12-22T15:14:59+08:00"))
    assert source.fetch("000300", "2026-12-22", "2026-12-23")["rows"] == []
    assert source.fetch("000300", "2026-12-19", "2026-12-20")["rows"] == []
    source.requests.get.assert_not_called()


def test_calendar_end_is_not_guessed(monkeypatch):
    monkeypatch.setattr(source, "_sessions", lambda: (date(2026, 12, 21),))
    mock_data(monkeypatch, [quote("20261221")], snapshot("20261221"))
    a = source.fetch("000300", "2026-12-21", "2026-12-22")
    assert {v["series"] for v in a["rows"]} == {"close", "volume", "amount"}
    assert any("日历" in s for s in a["warnings"])


def test_read_only_calendar_and_late_prefetch(monkeypatch):
    # 用已知交易月模拟内置日历到期。不使用推测的未来节假日安排。
    regular = source._base_sessions()
    base = tuple(d for d in regular if d < date(2026, 12, 1))
    december = tuple(d for d in regular if d >= date(2026, 12, 1) and d.year == 2026)
    monkeypatch.setattr(source, "_base_sessions", lambda: base)
    source._calendar_month.return_value = december
    assert source._sessions() == base
    source._calendar_month.assert_not_called()
    assert not source._month_file(december[0]).exists()
    mock_data(monkeypatch, [quote("20261130")], snapshot("20261130"))
    a = source.fetch("000300", "2026-11-30", "2026-11-30")
    assert not a["warnings"]
    assert series(a, "pe")[0]["available_at"] == "2026-12-01T09:30:00+08:00"
    source._calendar_month.assert_called_once_with(2026, 12, date(2026, 12, 22))
    files = list((source.HOME / "szse-calendar").iterdir())
    assert len(files) == 1 and files[0].name == "2026-12.json"
    assert json.loads(files[0].read_text())["source"] == "szse_calendar"
    source._sessions.cache_clear()
    source._calendar_month.reset_mock()
    assert source._sessions() == base + december
    source._calendar_month.assert_not_called()


def test_cold_start_restores_more_than_a_quarter_across_year_boundary(monkeypatch):
    # 在已知日历上模拟空缓存的新执行器，验证元旦、春节、五一均按交易所日期处理。
    regular = source._base_sessions()
    base = tuple(d for d in regular if d.year < 2026)
    monkeypatch.setattr(source, "_base_sessions", lambda: base)
    source._calendar_month.side_effect = lambda year, month, today: tuple(
        d for d in regular if (d.year, d.month) == (year, month)
    )
    mock_data(monkeypatch, [quote("20260430")], snapshot("20260430"))
    result = source.fetch("000300", "2026-04-30", "2026-04-30")
    assert not result["warnings"]
    assert [call.args[:2] for call in source._calendar_month.call_args_list] == [
        (2026, m) for m in range(1, 6)
    ]
    assert source._next_open(date(2025, 12, 31)) == "2026-01-05T09:30:00+08:00"
    assert source._next_open(date(2026, 2, 13)) == "2026-02-24T09:30:00+08:00"
    for kind in ("pe", "pb"):
        assert series(result, kind)[0]["available_at"] == "2026-05-06T09:30:00+08:00"
    source._sessions.cache_clear()
    source._calendar_month.reset_mock()
    assert source._sessions() == tuple(d for d in regular if d < date(2026, 6, 1))
    source._calendar_month.assert_not_called()


def test_calendar_stops_at_unpublished_month_and_recovers_next_hour(monkeypatch):
    regular = source._base_sessions()
    base = tuple(d for d in regular if d.year < 2026)
    monkeypatch.setattr(source, "_base_sessions", lambda: base)
    jan, feb, mar = [
        tuple(d for d in regular if (d.year, d.month) == (2026, month)) for month in (1, 2, 3)
    ]
    source._calendar_month.side_effect = [requests.Timeout(), jan, (), feb, mar]
    cutoff = date(2026, 3, 10)
    now = datetime.fromisoformat("2026-03-10T20:35:00+08:00")
    assert source._extend_calendar(cutoff, now, []) == base + jan
    assert source._extend_calendar(cutoff, now, []) == base + jan
    assert source._calendar_month.call_count == 3
    assert not source._month_file(feb[0]).exists()
    assert source._next_open(jan[-1]) is None
    assert source._extend_calendar(cutoff, now.replace(hour=21), []) == base + jan + feb + mar
    assert source._calendar_month.call_count == 5
    source.sleep.assert_called_once_with(1)


def test_unpublished_or_corrupt_calendar_stays_offline_until_next_update(monkeypatch):
    regular = source._base_sessions()
    base = tuple(d for d in regular if d < date(2026, 12, 1))
    monkeypatch.setattr(source, "_base_sessions", lambda: base)
    dest = source._month_file(date(2026, 12, 1))
    dest.parent.mkdir()
    dest.write_text("{", encoding="utf-8")
    assert source._sessions() == base
    source._calendar_month.assert_not_called()
    source._calendar_month.side_effect = requests.Timeout()
    mock_data(monkeypatch, [quote("20261130")], snapshot("20261130"))
    a = source.fetch("000300", "2026-11-30", "2026-12-01")
    b = source.fetch("000300", "2026-11-30", "2026-12-01")
    assert a == b and a["warnings"]
    assert not series(a, "pe") and not series(a, "pb")
    # 第一次查询允许一次短暂故障重试，同一小时的下一次查询复用失败结果。
    assert source._calendar_month.call_count == 2
    source.sleep.assert_called_once_with(1)
    assert source._sessions() == base
    assert dest.read_text() == "{"


@pytest.mark.parametrize(
    "days",
    [
        (),
        (date(2026, 12, 5),),
        (date(2026, 11, 30),),
        (date(2026, 12, 2), date(2026, 12, 1)),
        (date(2026, 12, 1),) * 2,
    ],
)
def test_invalid_exchange_sessions_are_never_persisted(days):
    assert not source._valid_month(date(2026, 12, 1), days)


def test_invalid_request_rejected_offline():
    for args in [
        ("999999", "2026-01-01", "2026-01-31"),
        ("000300", "20260230", "20261231"),
        ("000300", "2026-02-01", "2026-01-01"),
    ]:
        with pytest.raises(ValueError):
            source.fetch(*args)
    source.requests.get.assert_not_called()


def test_timeouts_are_bounded_and_redirects_refused(monkeypatch):
    blocked = Mock(status_code=302)
    get = Mock(return_value=blocked)
    monkeypatch.setattr(source.requests, "get", get)
    a = source.fetch("000300", "2026-12-19", "2026-12-21")
    assert not a["rows"] and len(a["warnings"]) == 2
    assert len(get.call_args_list) == 2
    assert get.call_args_list[0].kwargs["params"]["startDate"] == "20261221"
    for call in get.call_args_list:
        assert call.kwargs["allow_redirects"] is False
        assert max(call.kwargs["timeout"]) <= 15


def http_error(status, headers=None):
    response = requests.Response()
    response.status_code = status
    response.headers.update(headers or {})
    return response


@pytest.mark.parametrize(
    "failure",
    [
        requests.Timeout(),
        requests.ConnectionError(),
        requests.exceptions.ChunkedEncodingError(),
        http_error(408),
        http_error(500),
        http_error(502),
        http_error(503),
        http_error(504),
    ],
)
def test_transient_retry_keeps_exact_request_units_and_availability(monkeypatch, failure):
    history, pb = Mock(status_code=200), Mock(status_code=200)
    history.json.return_value = {"code": "200", "data": [quote("20261221")]}
    pb.json.return_value = {"code": "200", "data": snapshot("20261221")}
    get = Mock(side_effect=[failure, history, pb])
    monkeypatch.setattr(source.requests, "get", get)
    result = source.fetch("000300", "2026-12-21", "2026-12-21")
    assert not result["warnings"]
    assert get.call_args_list[0] == get.call_args_list[1]
    assert [call.args[0] for call in get.call_args_list] == [
        source._HISTORY,
        source._HISTORY,
        source._SNAPSHOT,
    ]
    assert series(result, "amount")[0]["value"] == 267_000_000
    assert series(result, "pe")[0]["available_at"] == "2026-12-22T09:30:00+08:00"
    source.sleep.assert_called_once_with(1)


@pytest.mark.parametrize(
    "failure",
    [
        http_error(401),
        http_error(403),
        http_error(404),
        http_error(429),
        http_error(503, {"Retry-After": "60"}),
        requests.exceptions.SSLError(),
        requests.exceptions.ProxyError(),
    ],
)
def test_access_restrictions_and_certificate_failures_are_not_retried(monkeypatch, failure):
    get = Mock(side_effect=[failure])
    monkeypatch.setattr(source.requests, "get", get)
    with pytest.raises(requests.RequestException):
        source._download(source._HISTORY)
    assert get.call_count == 1
    source.sleep.assert_not_called()


def test_retry_exhaustion_preserves_independent_snapshot(monkeypatch):
    pb = Mock(status_code=200)
    pb.json.return_value = {"code": "200", "data": snapshot("20261221")}
    get = Mock(side_effect=[requests.Timeout(), http_error(502), pb])
    monkeypatch.setattr(source.requests, "get", get)
    result = source.fetch("000300", "2026-12-21", "2026-12-21")
    assert [row["series"] for row in result["rows"]] == ["pb"]
    assert "HTTP 502" in result["warnings"][0]
    assert get.call_count == 3
    source.sleep.assert_called_once_with(1)
