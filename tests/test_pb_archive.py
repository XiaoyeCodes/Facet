"""月报解析只使用构造的测试数据，不保留第三方原文或下载文件。"""

import sqlite3
from datetime import date, datetime
from types import SimpleNamespace

import pytest
import requests

from prism.sources import pb_archive as pb

DAY = date(2015, 6, 30)
SEEN = datetime(2026, 10, 1, tzinfo=pb.BJT)
BODY = (
    "沪深 300 指数分析\n6月份沪深300指数，月末收盘 4000.11 点。\n"
    "定期分析报告\n内部资料 仅供交流 5\n"
    "6月末沪深 300 指数滚动市盈率为 12.1 倍，市净率 1.45 倍。"
    "公用事业市净率为 2.77 倍。图9：沪深300行业市盈率\n"
    "表1：成份指数市场数据\n沪深300 4000.11 12.5 1.31"
)


def _meta(day=DAY):
    name = "样例运行报告 (1).pdf"
    return dict(
        fileName=f"中证指数{day.year}年{day.month}月运行报告",
        reportFileName=name,
        filePath=pb._PDF + name,
        fileDate="2015-07-05",
        fileType="pdf",
    )


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "HOME", tmp_path)
    monkeypatch.setattr(pb, "now", lambda: SEEN)
    monkeypatch.setattr(pb, "sleep", lambda seconds: None)
    monkeypatch.setattr(pb, "_sessions", lambda: (date(2015, 6, 29), DAY, date(2015, 7, 31)))
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("不得访问真实网络"))
    return tmp_path


@pytest.mark.parametrize(
    "prefix,phrase",
    [
        ("定期分析报告\n4 / 25 \n", "从上月末3901.92点上涨至4000.11点"),
        ("定期分析报告\n内部资料 仅供交流 5\n", "最终报收于4000.11点"),
        ("", "从上月末3810.2点攀升至4000.11，高点为4081.13点"),
    ],
)
def test_prose_points_not_industry_or_table(prefix, phrase):
    text = BODY.replace("定期分析报告\n内部资料 仅供交流 5\n", prefix)
    text = text.replace("月末收盘 4000.11 点", phrase)
    assert pb._parse(text, DAY, 4000.10) == 1.45


@pytest.mark.parametrize(
    "text",
    [
        BODY.replace("6月末", "16月末"),
        BODY.replace("1.45", "未公布"),
        BODY.replace("1.45", "0"),
        BODY.replace("1.45", "2.1%"),
        BODY.replace("沪深 300 指数分析", "中证500指数分析"),
        BODY.replace("4000.11", "4000.13"),
        BODY.replace("公用事业", "6月末沪深300指数滚动市盈率为12倍，市净率为1.34倍。公用事业"),
    ],
)
def test_unverified_text_rejected(text):
    with pytest.raises(ValueError):
        pb._parse(text, DAY, 4000.11)


def test_duplicate_text_layout_uses_table_for_close_only():
    pages = [None] * 10
    pages[4] = SimpleNamespace(
        extract_text=lambda **kw: "2月月末沪深300指数滚动动市盈率为为12.34倍，市净率为1.45倍。"
    )
    pages[9] = SimpleNamespace(extract_text=lambda: "表1：成份指数市场数据\n沪深300 4000.11 12.1 1.21")
    reader = SimpleNamespace(pages=pages)
    assert pb._column_layout(reader, date(2017, 2, 28), 4000.11) == 1.45
    with pytest.raises(ValueError):
        pb._column_layout(reader, date(2017, 2, 28), 3900.91)


def test_publication_floor_and_separate_series(monkeypatch, isolated):
    headers = {"Last-Modified": "Sat, 30 Nov 2024 12:24:07 GMT"}
    response = SimpleNamespace(content=b"%PDF-pretend", headers=headers)
    monkeypatch.setattr(pb, "_request", lambda *args: response)
    metadata = SimpleNamespace(creation_date=datetime(2015, 7, 9), modification_date=None)
    page = SimpleNamespace(extract_text=lambda: BODY)
    monkeypatch.setattr(
        pb, "PdfReader", lambda raw: SimpleNamespace(pages=[None, None, page], metadata=metadata)
    )
    row = pb._read_report(None, _meta(), DAY, 4000.11, SEEN)
    assert row == dict(
        code="000300",
        date="2015-06-30",
        value=1.45,
        series="pb_archive",
        source="pb_archive",
        url=pb._HOME,
        available_at="2024-11-30T20:24:07+08:00",
    )
    headers["Last-Modified"] = "Sun, 05 Jul 2015 01:30:00 GMT"
    assert pb._read_report(None, _meta(), DAY, 4000.11, SEEN)["available_at"].startswith("2015-07-09")
    metadata.creation_date = None
    assert pb._read_report(None, _meta(), DAY, 4000.11, SEEN)["available_at"].startswith("2015-07-06")
    headers.clear()
    assert pb._read_report(None, _meta(), DAY, 4000.11, SEEN)["available_at"] == SEEN.isoformat()
    headers["Last-Modified"] = "Wed, 04 Mar 2037 04:00:00 GMT"
    with pytest.raises(ValueError):
        pb._read_report(None, _meta(), DAY, 4000.11, SEEN)


@pytest.mark.parametrize(
    "changes",
    [
        {"filePath": "https://example.org/untrusted.pdf"},
        {"filePath": pb._PDF + "../fake.pdf", "reportFileName": "../fake.pdf"},
        {"fileDate": "2015-06-29"},
        {"fileName": "中证指数2016年6月运行报告"},
    ],
)
def test_reject_bad_catalogue_entry_before_downloading(changes, isolated):
    with pytest.raises(ValueError):
        pb._read_report(None, dict(_meta(), **changes), DAY, 4000.11, SEEN)


def test_fetch_filters_completed_months_and_reuses_store(monkeypatch, isolated):
    db = sqlite3.connect(isolated / "prism.sqlite")
    db.execute("CREATE TABLE obs(day, code, series, source)")
    db.execute("INSERT INTO obs VALUES ('2015-06-30','000300','pb','csindex')")
    db.commit()
    assert not pb.fetch("000300", "2015-06-01", "2015-06-29")["rows"]
    assert not pb.fetch("000905", "2015-01-01", "2016-01-01")["rows"]
    with pytest.raises(ValueError):
        pb.fetch("000300", "2015-06-30", "2015-06-29")
    monkeypatch.setattr(pb, "_LIMIT", 1)
    monkeypatch.setattr(pb, "_catalogue", lambda client: {(2015, 6): _meta()})
    monkeypatch.setattr(pb, "_closes", lambda client, days: {DAY: 4000.11})
    monkeypatch.setattr(
        pb,
        "_read_report",
        lambda client, meta, day, close, seen: dict(date=day.isoformat(), value=1.45),
    )
    batch = pb.fetch("000300", "2015-06-01", "2015-07-31")
    assert batch["rows"] == [{"date": "2015-06-30", "value": 1.45}]
    assert "余下 1 期" in batch["warnings"][0]
    db.execute("INSERT INTO obs VALUES ('2015-06-30','000300','pb_archive','pb_archive')")
    db.commit()
    db.close()
    monkeypatch.setattr(pb, "_catalogue", lambda client: pytest.fail("已有月份不发请求"))
    assert pb.fetch("000300", "2015-06-01", "2015-06-30") == {"rows": [], "warnings": []}


def test_catalogue_official_url_and_unique_month(monkeypatch, isolated):
    rows = [_meta()]

    def request(client, url, **kwargs):
        assert url == pb._REPORTS
        assert kwargs["json"]["filter"]["analysis"] == ["index_running"]
        assert kwargs["json"]["filter"]["updateFreq"] == ["monthly"]
        return SimpleNamespace(json=lambda: dict(code="200", data=rows, total=len(rows)))

    monkeypatch.setattr(pb, "_request", request)
    assert pb._catalogue(None) == {(2015, 6): _meta()}
    rows.append(_meta())
    with pytest.raises(ValueError):
        pb._catalogue(None)


def test_price_must_be_same_code_and_traded(monkeypatch, isolated):
    row = dict(tradeDate="20150630", indexCode="000300", tradingVol=12, tradingValue=23, close=4000.11)
    rows = [dict(row, indexCode="000905"), dict(row, tradingVol=0), dict(row, tradeDate="20150629")]
    monkeypatch.setattr(
        pb, "_request", lambda *a, **kw: SimpleNamespace(json=lambda: dict(code="200", data=rows))
    )
    assert pb._closes(None, [DAY]) == {}
    rows.append(row)
    assert pb._closes(None, [DAY]) == {DAY: 4000.11}
    rows.append(dict(row, close=3900.34))
    with pytest.raises(ValueError):
        pb._closes(None, [DAY])


def test_failure_does_not_drop_valid_month_or_leak_response(monkeypatch, isolated):
    def read(client, meta, day, close, seen):
        if day == DAY:
            raise ValueError("sensitive response")
        return {"date": day.isoformat()}

    monkeypatch.setattr(pb, "_catalogue", lambda client: {(2015, 6): {}, (2015, 7): {}})
    monkeypatch.setattr(pb, "_closes", lambda client, days: {d: 4000.11 for d in days})
    monkeypatch.setattr(pb, "_read_report", read)
    batch = pb.fetch("000300", "2015-06-01", "2015-07-31")
    assert batch["rows"] == [{"date": "2015-07-31"}]
    assert "2015-06" in batch["warnings"][0] and "sensitive" not in str(batch)

    def fail(client):
        raise requests.Timeout("sensitive response")

    monkeypatch.setattr(pb, "_catalogue", fail)
    batch = pb.fetch("000300", "2015-01-01", "2015-07-31")
    assert not batch["rows"] and "Timeout" in str(batch) and "sensitive" not in str(batch)
