"""个人 A 股新开户月报的离线口径与网络边界测试。"""

import json
from datetime import datetime

import pytest
import requests

from prism.sources import retail


def _report(stamp, counts):
    year = stamp[:4]
    rows = []
    for number, count in enumerate(counts, 1):
        rows.append(
            {
                "MDATE": stamp,
                "TERM": f"{year}.{number:02d}",
                "A_PERSON": f"{count // 10000}.{count % 10000:04d}",
                "B_PERSON": "0.0001",
                "PERSON": f"{(count + 1) // 10000}.{(count + 1) % 10000:04d}",
                "A_ORG": "123.4567",
            }
        )
    total = sum(counts)
    rows.extend(
        [
            {
                "MDATE": stamp,
                "TERM": year + "年合计",
                "A_PERSON": f"{total // 10000}.{total % 10000:04d}",
            },
            {"MDATE": stamp, "TERM": "累计总户数", "A_PERSON": "42668.3370"},
        ]
    )
    return {"sqlId": retail._TABLE, "result": rows}


def test_fetch_uses_one_report_per_year_and_exact_personal_a_share_count(monkeypatch):
    now = datetime.fromisoformat("2023-03-01T00:01:00+08:00")
    monkeypatch.setattr(retail, "_now", lambda: now)
    requested = []

    def read(session, month, deadline):
        requested.append(month)
        if not month:
            return _report("202302", [1_490_534, 1_996_754] + [0] * 10)
        return _report(month, [1_111_111] * 12)

    monkeypatch.setattr(retail, "_read", read)
    data = retail.fetch()
    assert requested == ["", "202212", "202112"]
    assert data["source"] == "sse_retail"
    assert data["url"] == "https://www.sse.com.cn/"
    assert data["asof"] == "2023-02"
    assert data["seen"] == now.isoformat()
    assert json.loads(json.dumps(data)) == data
    items = data["items"]
    assert len(items) == 26
    assert items[0]["month"] == "2021-01"
    assert items[-2:] == [
        {"month": "2023-01", "accounts": 1_490_534},
        {"month": "2023-02", "accounts": 1_996_754},
    ]
    assert [row["month"] for row in items] == sorted({r["month"] for r in items})
    assert all(type(row["accounts"]) is int for row in items)


def test_excludes_zeros_unfinished_month_and_summary_rows():
    doc = _report("202303", [9_999, 0, 2_000_000])
    doc["result"].reverse()
    assert retail._parse_report(doc, "", "202303") == {"2023-01": 9_999}


def test_year_boundary_does_not_request_last_december_twice(monkeypatch):
    now = datetime.fromisoformat("2022-01-15T12:00:00+08:00")
    monkeypatch.setattr(retail, "_now", lambda: now)
    requested = []

    def read(session, month, deadline):
        requested.append(month)
        return _report("202112", [999_999] * 12)

    monkeypatch.setattr(retail, "_read", read)
    assert retail.fetch()["asof"] == "2021-12"
    assert requested == [""]


def test_no_published_data(monkeypatch):
    monkeypatch.setattr(retail, "_read", lambda *_: _report("202101", [0]))
    with pytest.raises(ValueError, match="暂无"):
        retail.fetch()


def test_expired_deadline_stops_before_next_request(monkeypatch):
    monkeypatch.setattr(retail, "monotonic", lambda: 16)
    with pytest.raises(ValueError, match="超时"):
        retail._read(None, "202112", 15)


@pytest.mark.parametrize(
    "value", [1.5, 2000001, "12", "3.4", "1.23456", "-0.0001", "NaN", None]
)
def test_refuse_changed_units_or_precision(value):
    with pytest.raises(ValueError, match="单位或精度"):
        retail._accounts(value)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(sqlId="COMMON_SSE_TZZ_M_ALL_ACCT_C"),
        lambda d: d.update(actionErrors=["upstream error"]),
        lambda d: d.update(result=[]),
        lambda d: d["result"].append(d["result"][0]),
        lambda d: d["result"][0].update(TERM="2021.01"),
        lambda d: d["result"][0].pop("A_PERSON"),
        lambda d: d["result"][0].update(PERSON="4.0000"),
        lambda d: d["result"][0].update(MDATE="202201"),
        lambda d: d["result"][-2].update(A_PERSON="1.0001"),
    ],
)
def test_inconsistent_rows_and_totals_are_rejected(change):
    doc = _report("202202", [123_456, 999_999])
    change(doc)
    with pytest.raises(ValueError):
        retail._parse_report(doc, "", "202305")


def test_future_or_mismatched_historical_report():
    doc = _report("202212", [123_456] * 12)
    with pytest.raises(ValueError, match="期次"):
        retail._parse_report(doc, "", "202211")
    with pytest.raises(ValueError, match="期次"):
        retail._parse_report(doc, "202112", "202302")


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (requests.Timeout("secret"), "超时"),
        (requests.ConnectionError("secret"), "网络"),
        (b"not JSON: secret", "格式"),
        (b"x" * 131_073, "大小"),
        (302, "不可用"),
        (429, "不可用"),
    ],
)
def test_network_failures_are_sanitized_and_not_retried(monkeypatch, response, reason):
    calls = []

    def get(self, url, **kwargs):
        calls.append(url)
        assert kwargs["allow_redirects"] is False
        assert kwargs["stream"] and kwargs["timeout"][1] <= 5
        if isinstance(response, Exception):
            raise response
        result = requests.Response()
        result.status_code = response if isinstance(response, int) else 200
        result._content = response if isinstance(response, bytes) else b"secret"
        result._content_consumed = True
        return result

    monkeypatch.setattr(requests.Session, "get", get)
    with pytest.raises(ValueError, match=reason) as exc:
        retail.fetch()
    assert "secret" not in str(exc.value)
    assert calls == ["https://query.sse.com.cn/commonQuery.do"]
