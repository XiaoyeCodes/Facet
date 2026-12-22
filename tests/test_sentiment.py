"""All posts in this file are invented test fixtures, never loaded by the app."""

import json
from datetime import date, timedelta

import pytest

from prism.sentiment import aggregate, classify

FRI, MON, TUE, WED, THU = DAYS = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]


def post(pid, text, day=FRI, *, platform="xhs", author=None, **overrides):
    return {
        "platform": platform,
        "post_id": str(pid),
        "author_id": author if author is not None else str(pid),
        "url": f"https://example.org/{platform}/{pid}",
        "features": classify(text),
        "source": platform,
        "sampling": "keyword",
        "scope": "固定查询 v1",
        "published_at": day + "T13:00:00+08:00",
        "available_at": day + "T17:00:00+08:00",
        **overrides,
    }


def results(posts, days=DAYS, **overrides):
    settings = dict(min_posts=1, min_days=1, window=3)
    rows = aggregate(posts, days, **{**settings, **overrides})
    json.dumps(rows, ensure_ascii=False, allow_nan=False)
    return {(r["date"], r["platform"]): r for r in rows}


@pytest.mark.parametrize(
    ("body", "labels"),
    [
        ("准备梭哈", {"allin"}),
        ("A 股我准备 ALL IN！", {"allin"}),
        (
            "我怕踏空，准备追涨、我打算加杠杆，明天就满仓梭哈",
            {"fomo", "chase", "leverage", "full", "allin"},
        ),
        ("我担心错过这波行情，忍不住想打板", {"fomo", "chase"}),
        ("A 股我决定借钱炒股", {"leverage"}),
        ("我决定借钱买股", {"leverage"}),
        ("我昨天加了两倍杠杆", {"leverage"}),
        ("SH600519 我准备再买点", {"add"}),
        ("没忍住加仓了", {"add"}),
        ("我想补仓沪深300，但我不准备追涨", {"add"}),
        ("我不准备加仓，但是想满仓", {"full"}),
        ("恐慌了，我准备割肉", {"panic"}),
        ("股市暴跌，我很恐慌，想清仓卖出", {"panic"}),
        ("我扛不住，要清仓", {"panic"}),
        ("我此前追涨了，现在只想割肉离场", {"chase", "panic"}),
        ("媒体报道：股民称会满仓。我准备加仓", {"add"}),
        ("我用看盘工具看 A 股，准备加仓", {"add"}),
        ("A股我打算追涨，美股我准备梭哈", {"chase"}),
    ],
)
def test_positive_and_local_scope(body, labels):
    item = classify(body)
    assert item["eligible"] and item["stock"]
    assert set(item["labels"]) == labels
    for key in labels:
        assert item[key] is True


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        ("千万别梭哈", "warning"),
        ("炒股千万不要追涨，不要满仓", "warning"),
        ("A股我不想梭哈", "negated"),
        ("不怕踏空，也不想追高", "negated"),
        ("我没打算加杠杆", "negated"),
        ("我准备梭哈？", "question"),
        ("如果我准备梭哈会怎样", "conditional"),
        ("如果沪深300明天上涨，我准备梭哈", "conditional"),
        ("我准备梭哈，才怪 [doge]", "sarcasm"),
        ("呵呵，我这就梭哈 A 股", "sarcasm"),
        ("朋友说准备梭哈", "reported"),
        ("投资者表示，准备梭哈", "reported"),
        ("我认为追涨很危险", "warning"),
        ("A股我慌了但不敢卖出", "negated"),
        ("“我准备梭哈”", "quoted"),
        ("A股融资买入额大增", "uncertain"),
    ],
)
def test_no_intent_but_discussion(body, kind):
    item = classify(body)
    assert item["eligible"] and item["kind"] == kind
    assert not item["labels"] and not item["allin"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("  \u200b", "empty"),
        ("我准备梭哈，私信我免费领牛股", "marketing"),
        ("A股我打算追高，进群每天都有好机会", "marketing"),
        ("我准备梭哈，加V，带你抓牛股", "marketing"),
        ("我开发了一个 A 股看盘工具，支持自动复盘，欢迎体验", "marketing"),
        ("转发微博//@作者:我准备满仓梭哈", "repost"),
        ("新华社报道，投资者担心踏空，准备加仓", "news"),
        ("据媒体报道：我准备满仓", "news"),
        ("美股我准备梭哈", "off_topic"),
        ("我打算满仓比特币", "off_topic"),
        ("我怕错过火车", "off_topic"),
        ("我准备再买点水果", "off_topic"),
        ("我想贷款买车", "off_topic"),
        ("我打算借钱买几双鞋子", "off_topic"),
        ("中秋送礼买茅台", "off_topic"),
        ("换季清仓大甩卖", "off_topic"),
        ("美股 TSLA 股票，准备满仓", "off_topic"),
        ("我准备梭哈这场麻将", "off_topic"),
        ("今天天气晴朗", "off_topic"),
    ],
)
def test_non_eligible_posts(body, reason):
    f = classify(body)
    assert f["reason"] == reason
    assert not f["labels"] and not f["eligible"]


def test_only_digest_and_nontextual_features():
    f = classify("  Ａ股 我准备梭哈！ https://example.org/abc?secret=123 ")
    assert f["digest"] == classify("a股我准备梭哈。")["digest"]
    assert f["digest"] != classify("a股我不准备梭哈。")["digest"]
    saved = json.dumps(f, ensure_ascii=False, allow_nan=False)
    assert "梭哈" not in saved and "secret" not in saved and "example.org" not in saved
    assert len(f["digest"]) == 64


def test_share_and_independent_overlapping_labels():
    batch = [
        post(i, s, sampling="general")
        for i, s in enumerate(
            [
                "我怕踏空，我准备追涨并加杠杆",
                "千万别梭哈",
                "我准备割肉",
                "家里养花",
                "A股带你赚钱，私信我",
                "据媒体报道：今天股市大涨",
            ]
        )
    ]
    r = results(batch)[FRI, "xhs"]
    assert (r["raw_count"], r["sample_count"], r["count"], r["authors"]) == (6, 4, 3, 3)
    assert r["stock_share"] == 75
    assert r["excluded"] == {"marketing": 1, "news": 1}
    assert r["flags"]["warning"] == 1
    assert r["fomo"] == r["leverage"] == r["chase"] == r["panic"] == pytest.approx(100 / 3)
    assert r["aggressive"] == r["panic"] and r["net"] == 0
    assert r["allin"] == 0
    assert len(r["evidence"]) == 3 and all("https://" in url for url in r["evidence"])
    assert results([{**p, "sampling": "keyword"} for p in batch])[FRI, "xhs"]["stock_share"] is None
    assert results(batch[:3])[FRI, "xhs"]["stock_share"] is None


def test_idempotence_order_copies_author_cap_and_unknown_author():
    posts = [
        post(1, "Ａ股准备梭哈！", author="A"),
        post(2, "a股 准备梭哈", author="B"),
        post(3, "A股观点三", author="A"),
        post(4, "A股观点四", author="A"),
        post(5, "A股观点五", author="A"),
        post(6, "A股观点六", author=""),
    ]
    expected = results(posts)
    assert results(list(reversed(posts)) + posts) == expected
    r = expected[FRI, "xhs"]
    assert (r["raw_count"], r["count"], r["authors"]) == (6, 3, 1)
    assert r["excluded"] == {"duplicate": 1, "author_cap": 1, "missing_author": 1}
    assert r["allin"] == pytest.approx(100 / 3)
    assert r["new_authors"] is None


def test_long_copied_text_cannot_repeat_on_next_session():
    text = "A股观察，沪深三百大盘今天震荡。以后每天收盘后我都会记录一次今天的市场变化和融资情况"
    rows = results([post(1, text), post(2, text + "！", MON), post(3, "我准备梭哈", MON)])
    assert rows[MON, "xhs"]["excluded"] == {"duplicate": 1}
    assert rows[MON, "xhs"]["count"] == 1


def test_calendar_weekend_timezone_and_late_backfill():
    saturday = post(1, "A股我准备梭哈", "2025-01-04", available_at=MON + "T15:59:59Z")
    # 16:00 UTC is already the next calendar day in Beijing.
    late = post(2, "A股我准备加杠杆", MON, available_at=MON + "T16:00:00Z")
    early = post(3, "A股我准备割肉", FRI)
    baseline = results([early, saturday])
    rows = results([late, saturday, early])
    assert rows[MON, "xhs"] == baseline[MON, "xhs"]
    assert rows[MON, "xhs"]["allin"] == rows[MON, "xhs"]["score"] == 100
    assert rows[MON, "xhs"]["available_at"] == MON + "T23:59:59+08:00"
    assert rows[TUE, "xhs"]["late_count"] == 1
    assert rows[TUE, "xhs"]["count"] is None and rows[TUE, "xhs"]["allin"] is None
    assert rows[TUE, "xhs"]["score"] is None and "迟到" in rows[TUE, "xhs"]["reason"]
    assert results([saturday], days=[MON])[MON, "xhs"]["count"] == 1
    assert results([late], days=[FRI, MON]) == {}


def test_never_project_old_posts_or_duplicates_into_history():
    duplicate = post(1, "A股我准备割肉", MON)
    original = post(1, "A股我准备满仓", FRI)
    old = post(2, "A股我决定追涨", "2024-07-01", available_at=MON + "T11:00:00+08:00")
    rows = results([duplicate, old, original])
    assert rows[FRI, "xhs"]["full"] == 100
    assert rows[MON, "xhs"]["late_count"] == 1 and rows[MON, "xhs"]["count"] is None


def test_warmup_gaps_and_scope_changes_never_fill_forward():
    posts = [
        post("a", "A股讨论", FRI),
        post("b", "A股我决定加仓", MON),
        post("c", "A股我准备梭哈", WED),
        post("d", "A股我决定补仓", THU, scope="换了查询"),
    ]
    rows = results(posts, window=2)
    assert rows[FRI, "xhs"]["score"] is None and "历史" in rows[FRI, "xhs"]["reason"]
    assert rows[MON, "xhs"]["score"] == 100
    assert (TUE, "xhs") not in rows
    assert rows[WED, "xhs"]["history_days"] == 1 and rows[WED, "xhs"]["speed"] is None
    assert rows[THU, "xhs"]["history_days"] == 0 and rows[THU, "xhs"]["score"] is None
    assert results(posts, window=1)[WED, "xhs"]["score"] is None
    assert results(posts, min_posts=2)[MON, "xhs"]["score"] is None
    assert not aggregate([], DAYS)


def test_mixed_or_version_mismatched_samples_have_no_score():
    posts = [
        post(1, "A股讨论"),
        post(2, "A股追涨", MON),
        post(3, "A股准备梭哈", MON, sampling="general"),
    ]
    r = results(posts)[MON, "xhs"]
    assert r["score"] is None and "口径" in r["reason"] and r["stock_share"] is None
    posts[-1]["features"] = {"version": "obsolete"}
    assert results(posts)[MON, "xhs"]["excluded"]["other_version"] == 1


def test_volume_alone_does_not_imply_greed_or_extreme():
    posts = [
        post(1, "A股话题甲", author="A"),
        post(2, "A股话题乙", MON, author="A"),
        post(3, "A股话题丙", TUE, author="A"),
        post(4, "A股话题丁", TUE, author="B"),
    ]
    r = results(posts)[TUE, "xhs"]
    assert r["volume_change"] == r["author_change"] == 100
    assert r["volume_rank"] == 100 and r["allin_rank"] == 50
    assert r["score"] == 50 and r["extreme"] is False and r["speed"] == 0
    assert r["new_authors"] == 1


def test_truncated_and_foreign_posts_are_separate_from_broad():
    posts = [
        post(
            1,
            "A股我准备梭哈",
            FRI,
            platform="v2ex",
            sampling="truncated",
            available_at=MON + "T17:00:00+08:00",
        ),
        post(2, "我准备梭哈", MON, platform="v2ex", sampling="truncated"),
        post(3, "我开发了一个A股看盘工具", MON, platform="v2ex", sampling="truncated"),
        post(4, "A股我决定补仓", MON, sampling="truncated"),
        post(5, "A股准备加仓", TUE, platform="v2ex", sampling="general"),
    ]
    rows = results(posts, min_platforms=1, weights={"v2ex": 1, "xhs": 1})
    assert (FRI, "v2ex") not in rows
    r = rows[MON, "v2ex"]
    assert r["late_count"] == r["count"] == r["authors"] == 1
    assert r["excluded"] == {"market_unspecified": 1, "marketing": 1}
    assert r["allin"] == 100 and r["score"] is None and r["stock_share"] is None
    assert rows[TUE, "broad"]["coverage"] == 0
    for field in ("count", "authors", "sample_count", "raw_count", "late_count"):
        assert rows[MON, "broad"][field] is None
    assert rows[TUE, "v2ex"]["score"] is None


def test_broad_contributions_weights_and_coverage_effect():
    posts = [post(1, "A股盘中小记", FRI, platform=p) for p in ("xhs", "weibo", "douyin")] + [
        post(2, "A股我准备梭哈", MON),
        post(2, "A股我准备割肉", MON, platform="weibo"),
        post(2, "A股市场讨论", MON, platform="douyin"),
        post(3, "A股我准备梭哈", TUE),
        post(3, "A股我准备割肉", TUE, platform="weibo"),
        post(4, "A股我准备割肉", WED),
    ]
    rows = results(posts, weights={"xhs": 2, "weibo": 1, "douyin": 1})
    r = rows[MON, "broad"]
    assert r["count"] == r["authors"] == r["coverage"] == 3
    assert [c["weight"] for c in r["contributors"]] == [0.5, 0.25, 0.25]
    assert r["score"] == sum(c["contribution"] for c in r["contributors"]) == 62.5
    assert r["allin_rank"] == 75 and r["volume_rank"] == 50
    assert r["allin"] == 50 and r["panic"] == 25
    assert r["new_authors"] == 3
    r = rows[TUE, "broad"]
    assert r["lost_platforms"] == ["douyin"]
    assert r["score"] == pytest.approx((75 * 2 + 25) / 3)
    assert r["score_change"] == pytest.approx(r["common_change"] + r["coverage_effect"])
    assert r["coverage_effect"] != 0
    r = rows[WED, "broad"]
    assert r["coverage"] == 1 and r["score"] is None and not r["contributors"]
    assert r["allin_rank"] is None and r["volume_rank"] is None
    assert results(posts, weights={"xhs": 1, "weibo": 0})[MON, "broad"]["score"] is None


def test_daily_replay_is_identical_with_future_records_and_fractional_weights():
    days = [
        d.isoformat() for n in range(30) if (d := date(2025, 3, 3) + timedelta(days=n)).weekday() < 5
    ]
    posts = [
        post(
            f"{i}-{j}",
            f"A股观察{i}-{j}" + ("我准备梭哈" if i == 20 else ""),
            d,
            platform=p,
            author=str(j),
        )
        for i, d in enumerate(days)
        for p in ("xhs", "weibo", "douyin")
        for j in range(10)
    ]
    weights = {"xhs": 0.1, "weibo": 0.7, "douyin": 0.1}
    full = aggregate(posts, days, weights=weights)
    # Default settings require 20 earlier qualified sessions, not 20 including today.
    broad = [r for r in full if r["platform"] == "broad"]
    assert all(r["score"] is None for r in broad[:20])
    assert broad[20]["score"] == broad[20]["allin_rank"] == broad[20]["allin"] == 100
    assert broad[20]["volume_rank"] == 50 and broad[20]["new_authors"] == 0
    for k in (1, 19, 20, 21, 22):
        historical = [p for p in posts if p["available_at"][:10] <= days[k - 1]]
        replay = aggregate(historical, days[:k], weights=weights)
        assert replay == full[: k * 4]


@pytest.mark.parametrize(
    "overrides",
    [
        {"window": 0},
        {"min_days": 4},
        {"min_posts": False},
        {"min_platforms": -1},
        {"weights": {"xhs": float("nan")}},
        {"weights": {"xhs": -1}},
    ],
)
def test_invalid_config_rejected(overrides):
    with pytest.raises(ValueError):
        results([post(1, "准备梭哈")], **overrides)


def test_invalid_dates_rejected():
    with pytest.raises(ValueError, match="升序"):
        results([post(1, "准备梭哈")], [MON, FRI])
    with pytest.raises(ValueError, match="时区"):
        results([post(1, "准备梭哈", published_at=FRI + "T11:00:00")])
    with pytest.raises(ValueError, match="早于"):
        results([post(1, "准备梭哈", available_at=FRI + "T09:00:00+08:00")])
