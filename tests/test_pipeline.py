"""Offline API integration tests. All prices, posts and annotations are synthetic test data."""

import csv
import io
import json
import math
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from prism import ai, app, db, research, settings, update
from prism.sources import opinions, social, valuation

LOCAL = {"x-prism": "local"}
FIELDS = {"social": social.CSV_FIELDS, "opinions": opinions.CSV_FIELDS, "valuation": update.VAL_FIELDS}
PRIVATE = ("raw-author-", "raw-post-", "私密测试原文", "test-query-token", "test-fragment")


@pytest.fixture
def desk(monkeypatch, tmp_path):
    # Do not consult local credentials, settings, calendar extensions or databases.
    env = {"PRISM_DEEPSEEK_FILE": str(tmp_path / "absent.txt")}
    for module in (ai, social):
        monkeypatch.setattr(module, "os", SimpleNamespace(getenv=env.get))
    monkeypatch.setattr(settings, "HOME", tmp_path)
    monkeypatch.setattr(valuation, "HOME", tmp_path)
    valuation._sessions.cache_clear()
    days = [d.isoformat() for d in valuation._sessions() if d.year == 2024][:210]
    clock = SimpleNamespace(at=datetime.fromisoformat(days[-1] + "T21:00:00+08:00"))
    for module in (app, db, research, update):
        monkeypatch.setattr(module, "now", lambda: clock.at)
    for module in (opinions, social):
        monkeypatch.setattr(module, "_now", lambda: clock.at)

    cfg = settings.settings()
    cfg.update(
        start=days[0],
        indices={"000300": "测试基准"},
        update_enabled=False,
        temperature_weights={"fear": 3, "broad": 2},
        valuation_sources={"pe": "import_test", "pb": "import_test"},
    )
    cfg["social"]["weights"] = {"xhs": 4, "weibo": 1, "douyin": 7}
    store = db.Store(tmp_path)
    prices = [
        dict(
            code="000300",
            date=day,
            series=series,
            value=value,
            source="test_price",
            url="https://example.invalid/test",
            available_at=day + "T15:15:00+08:00",
        )
        for i, day in enumerate(days)
        for series, value in (
            ("close", 3000 + i + 70 * math.sin(i / 8)),
            ("volume", 100000 + (i * 723) % 5700),
        )
    ]
    store.save("quotes", prices)
    try:
        with TestClient(app.create_app(db=store, cfg=cfg, auto=False)) as client:
            yield client, store, days, clock
    finally:
        valuation._sessions.cache_clear()


def _csv(kind, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS[kind])
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def _import(client, kind, rows, status=200):
    response = client.post(f"/api/import/{kind}", content=_csv(kind, rows), headers=LOCAL)
    assert response.status_code == status, response.text
    assert all(token not in response.text for token in PRIVATE)
    return response.json()


def _export(client, kind, **params):
    response = client.get(f"/api/export/{kind}", params=params)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith(b"\xef\xbb\xbf")
    assert all(token not in response.text for token in PRIVATE)
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


def _post(platform, day, i, positive):
    host = {"xhs": "www.xiaohongshu.com/explore", "weibo": "weibo.com/test"}[platform]
    action = "我准备梭哈" if positive else "我准备割肉"
    return dict(
        platform=platform,
        source=platform,
        scope="仅测试 v1",
        sampling="keyword",
        post_id=f"raw-post-{day}-{i}",
        author_id=f"raw-author-{i}",
        text=f"A股{action}。私密测试原文,{day}第{i}条",
        url=f"https://{host}/test-{day}-{i}?token=test-query-token#test-fragment",
        published_at=day + "T12:00:00+08:00",
        available_at=day + "T13:00:00+08:00",
    )


def _panel(platform, days):
    # Twenty alternating sessions at ±20 net, then two extremes, five ties and a new high.
    balance = [4, 6] * 10 + [9, 1] + [5] * 5 + [10]
    return [
        _post(platform, day, i, (i < bullish) == (platform == "xhs"))
        for day, bullish in zip(days[-28:], balance, strict=True)
        for i in range(10)
    ]


def test_authorization_gaps_then_two_platform_activation_and_history(desk):
    client, store, days, clock = desk
    initial = client.get("/api/overview").json()
    assert initial["latest"]["fear"] is not None
    for name in ("xhs", "weibo", "douyin", "broad", "temperature", "allin"):
        assert initial["latest"][name] is None and initial["counts"][name] == 0
    assert client.get("/api/social").json()["items"] == []
    sources = client.get("/api/sources").json()
    assert not sources["ai"]["configured"]
    providers = {p["id"]: p for p in sources["items"]}
    for p in ("xhs", "weibo", "douyin"):
        assert providers[p]["stats"] is None and "授权" in providers[p]["access"]

    xhs = _panel("xhs", days)
    assert _import(client, "social", xhs) == {"n": 280, "inserted": 280, "sources": ["xhs"]}
    single = client.get("/api/overview").json()
    assert single["latest"]["xhs"] == 100
    assert single["social"]["broad"]["coverage"] == 1
    assert single["latest"]["broad"] is single["latest"]["temperature"] is None
    clock.at += timedelta(seconds=1)
    assert _import(client, "social", _panel("weibo", days))["inserted"] == 280
    page = client.get("/api/overview").json()
    broad = page["social"]["broad"]
    assert broad["coverage"] == 2 and broad["missing_platforms"] == ["douyin"]
    assert broad["count"] == broad["authors"] == 20
    assert [
        (r["platform"], r["weight"], r["score"], r["contribution"]) for r in broad["contributors"]
    ] == [("xhs", 0.8, 100, 80), ("weibo", 0.2, 0, 0)]
    assert page["counts"]["temperature"] == page["counts"]["broad"] == 8
    assert page["social"]["xhs"]["hits"] == {"allin": 10, "aggressive": 10}
    assert page["social"]["weibo"]["hits"] == {"panic": 10}
    assert page["social"]["douyin"] is None

    fields = "fear,temperature,xhs,weibo,broad,allin,xhs_volume,douyin"
    history = client.get("/api/history", params={"length": 28, "fields": fields}).json()
    assert history["date"] == days[-28:]
    assert history["douyin"] == [None] * 28
    assert history["xhs_volume"] == [None] * 20 + [50] * 8
    assert history["broad"] == history["allin"] == [None] * 20 + [80, 20] + [50] * 5 + [80]
    assert history["temperature"][:20] == [None] * 20
    for i in range(-8, 0):
        expected = (3 * history["fear"][i] + 2 * history["broad"][i]) / 5
        assert history["temperature"][i] == pytest.approx(expected, abs=1e-6)
    assert history["temperature"][-1] == page["latest"]["temperature"]
    trends = client.get("/api/trends?length=28").json()
    for field in ("date", "fear", "broad", "temperature"):
        assert trends[field] == history[field]
    assert trends["base"] == days[-28] and trends["relative"]["000300"][0] == 0
    assert store.stats()["weibo"]["n"] == 280
    exported = _export(client, "history")
    assert len(exported) == len(days) and exported[-9]["temperature"] == ""
    assert float(exported[-1]["temperature"]) == history["temperature"][-1]
    events = _export(client, "events", signal="broad")
    assert [(e["date"], e["group"], e["entry_date"], e["exit_date"]) for e in events] == [
        (days[-8], "high", days[-7], days[-2]),
        (days[-7], "low", days[-6], days[-1]),
    ]
    recorded = client.get("/api/backtest?signal=broad&vintage=recorded").json()
    assert recorded["n_scores"] == recorded["n_days"] == 1 and recorded["n_events"] == 0
    assert len(_export(client, "snapshots")) == 2


def test_dedup_late_arrivals_and_private_fields(desk):
    client, store, days, _ = desk
    original = _post("xhs", days[-2], 0, True)
    assert _import(client, "social", [original, original])["n"] == 1
    assert _import(client, "social", [dict(original, text="A股我准备割肉")])["inserted"] == 0
    previous = client.get("/api/trace", params={"date": days[-2]}).json()
    assert previous["social"][0]["allin"] == 100
    on_time = _post("xhs", days[-1], 1, False)
    copy = dict(_post("xhs", days[-1], 2, False), text=on_time["text"])
    late = dict(_post("xhs", days[-2], 3, True), available_at=days[-1] + "T15:00:00+08:00")
    assert _import(client, "social", [on_time, copy, late])["inserted"] == 3
    assert client.get("/api/trace", params={"date": days[-2]}).json() == previous
    row = client.get("/api/social").json()["summary"]["xhs"]
    assert (row["raw_count"], row["count"], row["late_count"]) == (3, 1, 1)
    assert row["excluded"] == {"late": 1, "duplicate": 1}
    assert row["panic"] == 100 and row["allin"] == 0 and row["score"] is None
    assert len(row["evidence"]) == 1 and "?" not in row["evidence"][0]
    assert [job["inserted"] for job in store.jobs()] == [3, 0, 1]
    saved = store.query("SELECT * FROM posts")
    assert len(saved) == 4
    assert store.stamp("xhs", original["author_id"]) in {r["author"] for r in saved}
    assert store.stamp("xhs", original["post_id"]) in {r["pid"] for r in saved}
    assert all(token not in json.dumps(saved, ensure_ascii=False) for token in PRIVATE)
    for endpoint in ("overview", "social", "sources", "status", "trace?date=" + days[-1]):
        response = client.get("/api/" + endpoint)
        assert response.status_code == 200
        assert all(token not in response.text for token in PRIVATE)
    for kind in ("social", "snapshots"):
        assert _export(client, kind)
    answer = client.post("/api/ask", headers=LOCAL, json={"question": "小红书讨论量如何？"})
    assert answer.status_code == 200 and answer.json()["answer"] is None
    assert "xiaohongshu.com" not in answer.text and all(token not in answer.text for token in PRIVATE)


def test_templates_atomic_rejection_and_local_request_validation(desk):
    client, store, days, _ = desk
    for kind in FIELDS:
        assert client.get("/api/template/" + kind).content == _csv(kind, [])
        _import(client, kind, [], status=422)
    for path in (
        "template/unknown",
        "export/unknown",
        "history?length=-1",
        "export/independent?horizon=12",
        "overview?code=123456",
    ):
        assert client.get("/api/" + path).status_code == 422
    original = _post("xhs", days[-1], 1, True)
    other = _post("xhs", days[-1], 2, True)
    for changes in (
        dict(author_id=""),
        dict(url="https://weibo.com/test/1"),
        dict(available_at=days[-2] + "T20:00:00+08:00"),
        dict(post_id=original["post_id"]),
    ):
        _import(client, "social", [original, dict(other, **changes)], status=422)
    data = _csv("social", [original])
    for headers in ({}, {**LOCAL, "origin": "https://example.invalid"}):
        assert client.post("/api/import/social", content=data, headers=headers).status_code == 403
    assert client.post("/api/import/social", content=b"\xff", headers=LOCAL).status_code == 422
    assert store.query("SELECT * FROM posts") == [] and store.jobs() == []


def test_same_second_valuation_imports_preserve_latest_recorded_trace(desk):
    client, _, days, _ = desk
    row = dict(
        code="000300",
        series="pe",
        date=days[-1],
        value=15,
        available_at=days[-1] + "T18:00:00+08:00",
        source="import_test",
        url="https://example.invalid/valuation",
    )
    _import(client, "valuation", [row, row], status=422)
    _import(client, "valuation", [row, dict(row, series="pb", value="nan")], status=422)
    assert _import(client, "valuation", [row])["inserted"] == 1
    assert _import(client, "valuation", [dict(row, series="pb", value=1.3)])["inserted"] == 1
    assert len(_export(client, "snapshots")) == 1
    for vintage in ("recorded", "history"):
        trace = client.get("/api/trace", params={"date": days[-1], "vintage": vintage}).json()
        assert trace["pe"] == 15 and trace["pb"] == 1.3
        assert trace["inputs"]["pb"]["source"] == "import_test"


def test_opinion_review_distinguishes_late_and_contemporaneous_records(desk):
    client, store, days, _ = desk
    first = dict(
        id="test-1",
        source="test_annotation",
        url="https://example.invalid/first",
        published_at=days[-2] + "T12:00:00+08:00",
        available_at=days[-1] + "T13:00:00+08:00",
        kind="测试",
        summary="仅测试用的合成标注",
        scope="A股",
        horizon="未明",
        direction=-1,
        verified=True,
        reason="测试回顾",
    )
    second = dict(
        first,
        id="test-2",
        url="https://example.invalid/second",
        direction=2,
        published_at=days[-1] + "T12:00:00+08:00",
    )
    _import(client, "opinions", [first, dict(second, verified=False)], status=422)
    assert _import(client, "opinions", [first, second])["inserted"] == 2
    # The ID conflict only becomes visible during persistence. Undo the preceding insert.
    new = dict(first, id="test-3", url="https://example.invalid/third")
    conflict = dict(second, url="https://example.invalid/other")
    _import(client, "opinions", [new, conflict], status=422)
    failed = store.jobs()[0]
    assert failed["status"] == "failed" and failed["inserted"] == 0 and failed["warnings"]
    assert len(store.query("SELECT * FROM statements")) == 2
    result = client.get("/api/opinions").json()
    assert result["summary"]["eligible"] == 2 and result["summary"]["changes"] == 1
    history = client.get("/api/history?length=2&fields=view,review").json()
    assert history == {"date": days[-2:], "view": [None, 100], "review": [25, 100]}
    assert {r["id"] for r in _export(client, "opinions")} == {"test-1", "test-2"}
