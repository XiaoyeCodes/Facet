"""中债历史查询的离线验证。测试值只在内存中生成。"""

from datetime import datetime
from unittest.mock import Mock

import pytest
import requests

from prism.sources import bond


@pytest.fixture
def get(monkeypatch):
    monkeypatch.setattr(bond, "now", lambda: datetime.fromisoformat("2026-12-22T17:29:59+08:00"))
    monkeypatch.setattr(bond, "sleep", Mock())
    read = Mock(side_effect=AssertionError("未模拟的请求"))
    monkeypatch.setattr(requests.Session, "get", read)
    return read


def response(*points, curve="中债国债收益率曲线", title="10<!-- 年 -->年"):
    table = f"<tr><td>曲线名称</td><td>日期</td><td>30年</td><td>{title}</td><td>7年</td></tr>"
    for day, value in points:
        table += f"<tr><td>{curve}</td><td>{day}</td><td>2.4</td><td>{value}</td><td></td></tr>"
    return Mock(status_code=200, content=f'<div id="gjqxData"><table>{table}</table></div>'.encode())


def test_percentage_order_and_cutoff(get):
    get.side_effect = [
        response(("2026-12-21", "1.5150"), ("2026-12-18", "1.52"), ("2026-12-18", "1.5200"))
    ]
    result = bond.fetch("ALL", "2026-12-18", "2027-01-10")
    assert not result["warnings"]
    assert [r["date"] for r in result["rows"]] == ["2026-12-18", "2026-12-21"]
    assert result["rows"][-1] == dict(
        code="ALL",
        series="bond10",
        date="2026-12-21",
        value=1.515,
        source="chinabond",
        url=bond.SOURCES[0]["url"],
        available_at="2026-12-21T17:30:00+08:00",
    )
    get.assert_called_once_with(
        "https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/historyQuery",
        params=dict(
            startDate="2026-12-18", endDate="2026-12-21", gjqx="10", qxId="hzsylqx", locale="cn_ZH"
        ),
        timeout=(5, 15),
        allow_redirects=False,
    )


def test_day_of_release(get, monkeypatch):
    assert not bond.fetch("ALL", "2026-12-22", "2026-12-22")["rows"]
    get.assert_not_called()
    monkeypatch.setattr(bond, "now", lambda: datetime.fromisoformat("2026-12-22T17:30:00+08:00"))
    get.side_effect = [response(("2026-12-22", "1.54"))]
    assert bond.fetch("ALL", "2026-12-22", "2026-12-22")["rows"][0]["value"] == 1.54


def test_annual_queries_and_weekend_workday(get):
    get.side_effect = [response(("2007-01-04", "3.1")), response(("2006-12-31", "3.0"))]
    result = bond.fetch("ALL", "2004-01-01", "2007-01-09")
    assert [r["date"] for r in result["rows"]] == ["2006-12-31", "2007-01-04"]
    intervals = [call.kwargs["params"] for call in get.call_args_list]
    assert [(p["startDate"], p["endDate"]) for p in intervals] == [
        ("2007-01-01", "2007-01-09"),
        ("2006-03-01", "2006-12-31"),
    ]


@pytest.mark.parametrize(
    "bad",
    [
        response(("2026-12-21", "1.54"), curve="中债商业银行普通债收益率曲线(AAA)"),
        response(("2026-12-21", "1.54"), title="1年"),
        response(("2026-12-21", "1.54"), ("2026-12-21", "1.55")),
        response(("2026-12-21", "NaN")),
        response(("2026-12-21", "")),
        response(("2026-12-22", "1.54")),
        Mock(status_code=200, content=b"<html>login</html>"),
    ],
)
def test_reject_wrong_curve_maturity_dates_and_values(get, bad):
    get.side_effect = [bad]
    result = bond.fetch("ALL", "2026-12-21", "2026-12-21")
    assert result["warnings"] and not result["rows"]


@pytest.mark.parametrize(
    "failure",
    [
        Mock(status_code=302),
        Mock(status_code=403),
        Mock(status_code=429),
        requests.Timeout("private response details"),
    ],
)
def test_network_error_preserves_successful_window_and_stops(get, failure):
    get.side_effect = [response(("2026-12-21", "1.52")), failure]
    result = bond.fetch("ALL", "2006-01-01", "2026-12-21")
    assert len(result["rows"]) == 1 and get.call_count == 2
    assert result["warnings"] and "private" not in str(result)


def test_empty_holiday_and_invalid_requests(get):
    get.side_effect = [response()]
    assert bond.fetch("ALL", "2026-12-20", "2026-12-20") == {"rows": [], "warnings": []}
    assert not bond.fetch("ALL", "2005-01-01", "2005-12-31")["rows"]
    for args in [
        ("000300", "2026-01-01", "2026-01-02"),
        ("ALL", "20260101", "2026-01-02"),
        ("ALL", "2026-01-02", "2026-01-01"),
    ]:
        with pytest.raises(ValueError):
            bond.fetch(*args)
    assert get.call_count == 1


def test_truncated_page_reports_gap_without_filling_it(get):
    get.side_effect = [response(("2026-12-21", "1.51"), ("2026-12-01", "1.54"))]
    result = bond.fetch("ALL", "2026-12-01", "2026-12-21")
    assert len(result["rows"]) == 2
    assert "15 天" in result["warnings"][0]
