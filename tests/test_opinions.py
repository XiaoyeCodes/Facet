"""离线测试。示意帖子只在内存和 pytest 临时目录中使用。"""

import csv
import io
import json
from datetime import datetime

import pytest
import requests

from prism.db import Store
from prism.factors import opinion_days
from prism.sources import opinions as op

NOW = "2026-12-22T17:30:00+08:00"
ROW = dict(
    id="example",
    source="test",
    url="https://example.org/statement/1",
    published_at="2025-03-14T08:00:00Z",
    available_at="",
    kind="采访",
    summary="测试用中性判断",
    scope="A股",
    horizon="中期",
    direction=0,
    verified="true",
    reason="仅作结构测试",
)


def encode(*rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=op.CSV_FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return "\ufeff" + out.getvalue()


def profile(*posts):
    return "<title>李大霄的微博_新浪新闻</title>" + "".join(posts)


def post(n=1, words="A股并非没有调整可能", when="2026-12-21 09:41", author="李大霄"):
    return f"""
    <a class="post-link" href="/news/detail/{n:016d}.html">
    <div class="uname">{author}</div><span class="ava-verify"></span>
    <div class="time">{when}<span>来自网页</span></div>
    <div class="post-text">{words}</div></a>
    """


def test_dates_keep_original_time_and_block_backfill_in_live(monkeypatch):
    monkeypatch.setattr(op, "_now", lambda: datetime.fromisoformat(NOW))
    (row,) = op.parse_csv(encode(ROW, ROW))
    assert row["published_at"] == "2025-03-14T16:00:00+08:00"
    assert row["available_at"] == NOW
    assert row["verified"] and row["eligible"] and row["direction"] == 0
    sessions = ["2025-03-14", "2025-03-17", NOW[:10]]
    assert opinion_days([row], sessions, "live") == {}
    assert opinion_days([row], sessions, "review") == {"2025-03-14": 50}


def test_only_provable_later_evidence_day_can_score():
    (row,) = op.parse_csv(
        encode(
            dict(
                ROW,
                published_at="2025-03-14T23:59+08:00",
                available_at="2025-03-16T00:00:00+08:00",
                direction=-2,
            )
        )
    )
    assert row["source_available_at"] == "2025-03-15T00:00:00+08:00"
    sessions = ["2025-03-14", "2025-03-17", "2025-03-18"]
    assert opinion_days([row], sessions) == {"2025-03-17": 0}


@pytest.mark.parametrize(
    "change",
    [
        {"url": "javascript:alert(1)"},
        {"url": "https://x:j@example.org/1"},
        {"url": "https://example.org/1?xsec_token=secret"},
        {"url": "https://example.org:secret/1"},
        {"related_urls": "http://example.org/a"},
        {"direction": "3"},
        {"direction": "0.5"},
        {"verified": "false"},
        {"verified": "yes"},
        {"available_at": "2025-03-14T06:00:00Z"},
        {"published_at": "2025-03-14 16:00:00"},
        {"source_available_at": "2025-03-14T07:59:59Z"},
        {"available_at": "2999-01-01T00:00:00Z"},
        {"timestamp": "00:01:42-00:01:00"},
        {"timestamp": "00:70:25"},
        {"summary": "=1+2"},
        {"id": ""},
        {"reason": ""},
    ],
)
def test_invalid_data_rejects_whole_csv(change):
    with pytest.raises(ValueError, match="第 2 行"):
        op.parse_csv(encode(dict(ROW, **change)))


def test_video_needs_timecode_and_unscored_is_not_neutral():
    video = dict(ROW, kind="直播回放", direction=1)
    assert not op.parse_csv(encode(video))[0]["eligible"]
    timed = dict(video, timestamp="00:02:42-00:03:16")
    assert op.parse_csv(encode(timed))[0]["eligible"]
    for item in [
        dict(ROW, direction=""),
        dict(ROW, verified=False, direction=""),
        dict(ROW, scope="A股·创业板"),
        dict(ROW, scope="港股"),
    ]:
        (row,) = op.parse_csv(encode(item))
        assert not row["eligible"]


def test_reposts_resolve_to_one_event_and_conflicts_are_not_silently_merged():
    url = "https://sina.cn/weibo/detail/0000000000000001.html?from=share"
    original = dict(ROW, related_urls=url)
    copy = dict(ROW, id="copy", url="https://www.sina.cn/news/detail/0000000000000001.html")
    with pytest.raises(ValueError, match="重复事件"):
        op.parse_csv(encode(original, copy))
    with pytest.raises(ValueError, match="重复事件"):
        op.parse_csv(encode(ROW, dict(ROW, direction=2)))
    (row,) = op.parse_csv(encode(original))
    items, stats = op._parse_profile(profile(post()), datetime.fromisoformat(NOW), op._urls(row))
    assert not items and stats["curated_matches"] == 1


def test_live_page_only_records_candidates_without_copying_raw_text():
    html = profile(
        post(),
        post(),
        post(2, "开播"),
        post(3, "转发微博//@他人:A股大涨"),
        post(4, "韩股回落#微博视频号迎新计划#"),
        post(5, author="别的作者"),
        post(6, when="2026-12-22 18:00"),
        post(7, when="2026-12-22 17:30"),
    )
    rows, stats = op._parse_profile(html, datetime.fromisoformat(NOW), set())
    assert [r["scope"] for r in rows] == ["A股", "韩国股市"]
    assert stats["malformed"] == 2 and stats["skipped"] == 4
    assert rows[0]["available_at"] == NOW
    assert rows[0]["source_available_at"] == "2026-12-21T09:42:00+08:00"
    assert all(not r["verified"] and not r["eligible"] and r["direction"] is None for r in rows)
    assert "并非没有" not in json.dumps(rows, ensure_ascii=False)


@pytest.mark.parametrize("failure", ["302", "403", "timeout", "layout"])
def test_interruption_keeps_static_references_but_does_not_claim_page_success(
    monkeypatch, tmp_path, failure
):
    target = tmp_path / "curated.csv"
    target.write_text(encode(ROW), encoding="utf-8")
    monkeypatch.setattr(op, "_CURATED", target)

    def get(url, **kwargs):
        assert url == op._PROFILE and kwargs["allow_redirects"] is False
        if failure == "timeout":
            raise requests.Timeout("private diagnostic")
        response = requests.Response()
        response.status_code = 200 if failure == "layout" else int(failure)
        response._content = b"<title>login</title>"
        return response

    monkeypatch.setattr(op.requests, "get", get)
    result = op.fetch()
    assert len(result["rows"]) == 1 and result["warnings"]
    assert "private diagnostic" not in str(result)
    assert "fetched_at" not in result["stats"]


def test_repeat_discovery_can_be_reviewed_once(tmp_path):
    db = Store(tmp_path)
    now = datetime.fromisoformat(NOW)
    candidates, _ = op._parse_profile(profile(post()), now, set())
    assert db.save("opinions", candidates) == 1
    assert db.save("opinions", candidates) == 0
    reviewed = op.parse_csv(encode(dict(ROW, id="event", related_urls=candidates[0]["url"])))
    db.save("opinions", reviewed)
    db.save("opinions", candidates)
    assert [r["id"] for r in db.opinions("2999-01-01T00:00:00+08:00")] == ["event"]


def test_curated_links_and_no_lookahead():
    rows = op.parse_csv(op._CURATED.read_text(encoding="utf-8-sig"))
    sources = {s["id"] for s in op.SOURCES}
    assert all(r["source"] in sources for r in rows)
    assert all(r["published_at"] <= r["source_available_at"] <= r["available_at"] for r in rows)
    assert {r["direction"] for r in rows if r["eligible"]}.issuperset({-1, 0, 1})
    assert all(r["timestamp"] for r in rows if r["kind"] == "视频" and r["verified"])
    (item,) = [r for r in rows if "5377227737009518" in r["url"]]
    assert item["eligible"] and item["direction"] == 1 and len(op._urls(item)) == 5
    assert item["source_available_at"] == "2026-12-17T21:35:00+08:00"
    assert not any(r["eligible"] for r in rows if r["kind"] == "时间存疑")
