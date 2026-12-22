"""纯离线测试。构造的记录仅用于测试，不写入应用数据库。"""

import csv
import io
import json
from collections import deque
from datetime import datetime
from email.message import Message
from http.client import IncompleteRead
from urllib.error import HTTPError

import pytest

from prism.sources import social

NOW = "2026-12-22T15:30:00+08:00"
POST = {
    "platform": "xhs",
    "post_id": "p01",
    "author_id": "a02",
    "text": "离线测试，多行\n文本",
    "published_at": "2026-12-20T16:30:00Z",
    "available_at": "",
    "source": "xhs",
    "url": "https://www.xiaohongshu.com/explore/p01?xsec_token=remove#remove",
    "scope": "测试样本-v1",
    "sampling": "keyword",
}


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    for platform in ("XHS", "WEIBO", "DOUYIN"):
        for key in ("URL", "TOKEN", "MAP"):
            monkeypatch.delenv(f"PRISM_{platform}_API_{key}", raising=False)
    monkeypatch.setattr(social, "_now", lambda: datetime.fromisoformat(NOW))
    monkeypatch.setattr(social, "_V2_REQUESTS", deque())


def encode(*rows):
    data = io.StringIO()
    writer = csv.DictWriter(data, fieldnames=social.CSV_FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return "\ufeff" + data.getvalue()


def test_import_preserves_scope_and_uses_first_seen():
    xhs, weibo = social.parse_csv(
        encode(
            POST,
            POST,
            dict(
                POST,
                platform="weibo",
                source="",
                sampling="general",
                url="https://weibo.com/120/p01",
                available_at="2026-12-21T02:00:01+08:00",
            ),
        )
    )
    assert xhs["text"] == POST["text"]
    assert xhs["available_at"] == NOW
    assert xhs["published_at"] == "2026-12-21T00:30:00+08:00"
    assert xhs["url"] == "https://www.xiaohongshu.com/explore/p01"
    assert weibo["source"] == "weibo"
    assert weibo["available_at"] == "2026-12-21T02:00:01+08:00"
    assert weibo["sampling"] == "general"


@pytest.mark.parametrize(
    "invalid",
    [
        {"available_at": "2026-12-20T23:59:59+08:00"},
        {"available_at": "2026-12-22T15:30:01+08:00"},
        {"published_at": "2026-12-29T00:00:00Z"},
        {"published_at": "2026-12-20 16:30:00"},
        {"platform": "other"},
        {"source": "weibo"},
        {"scope": ""},
        {"sampling": "hotlist"},
        {"text": " "},
        {"author_id": ""},
        {"url": "https://www.xiaohongshu.com.evil.invalid/explore/p01"},
        {"url": "https://secret@www.xiaohongshu.com/explore/p01"},
        {"url": "javascript:alert(1)"},
        {"url": "https://www.xiaohongshu.com:secret/a"},
        {"url": "https://weibo.com/abc/123"},
        {"url": "https://www.xiaohongshu.com/explore"},
        {"url": "https://www.xiaohongshu.com/search_result?q=test"},
    ],
)
def test_reject_unsupported_or_misleading_rows_without_leaking_text(invalid):
    with pytest.raises(ValueError) as exc:
        social.parse_csv(encode(dict(POST, **invalid)))
    assert "secret" not in str(exc.value)
    assert "离线测试" not in str(exc.value)


def test_csv_atomic_and_conflicts():
    with pytest.raises(ValueError, match="冲突"):
        social.parse_csv(encode(POST, dict(POST, text="不同文本")))
    with pytest.raises(ValueError, match="列名"):
        social.parse_csv(encode(POST).replace("text,", "scope,"))
    with pytest.raises(ValueError, match="没有"):
        social.parse_csv(encode())
    with pytest.raises(ValueError, match="列数"):
        social.parse_csv(encode() + "xhs,1,2")


def topic(node, post):
    return {
        "id": post,
        "title": "测试标题",
        "content": "测试内容",
        "node": {"name": node},
        "member": {"id": 8, "username": "unused"},
        "created": 1704067200,
        "deleted": 0,
    }


def test_public_api_skips_deleted_and_deduplicates(monkeypatch):
    def stub(url):
        node = url.split("=")[-1]
        entry = topic(node, 5 if node == "stock" else 6)
        return [entry, entry, {"deleted": 1}]

    monkeypatch.setattr(social, "_get_json", stub)
    response = social.fetch()
    assert response["warnings"] == []
    a, b = response["rows"]
    assert a["sampling"] == b["sampling"] == "truncated"
    assert a["scope"] == b["scope"]
    assert a["author_id"] == b["author_id"] == "8"
    assert a["published_at"] == "2024-01-01T08:00:00+08:00" and a["available_at"] == NOW
    assert a["text"] == "测试标题\n测试内容" and a["url"] == "https://www.v2ex.com/t/5"
    assert "unused" not in repr(response)


def test_feed_outage_does_not_mask_other_nodes(monkeypatch):
    def stub(url):
        if url.endswith("stock"):
            raise IncompleteRead(b"secret")
        return [topic("invest", 10)]

    monkeypatch.setattr(social, "_get_json", stub)
    response = social.fetch()
    assert len(response["warnings"]) == 1 and "stock" in response["warnings"][0]
    assert [row["post_id"] for row in response["rows"]] == ["10"]
    assert "secret" not in repr(response)


@pytest.mark.parametrize("has_more,sampling", [(True, "truncated"), (False, "keyword")])
def test_granted_mapping_and_upstream_throttle(monkeypatch, has_more, sampling):
    spec = {
        "scope": "固定查询-v1",
        "sampling": "keyword",
        "items": "data.items",
        "has_more": "data.next",
        "params": {"limit": 50},
        "fields": {
            "post_id": "id",
            "author_id": "author.ref",
            "title": "heading",
            "text": "body",
            "published_at": "time",
            "url": "link",
        },
    }
    monkeypatch.setenv("PRISM_DOUYIN_API_URL", "https://contract.invalid/posts")
    monkeypatch.setenv("PRISM_DOUYIN_API_TOKEN", "test-only")
    monkeypatch.setenv("PRISM_DOUYIN_API_MAP", json.dumps(spec))
    calls = []

    def stub(url, token=""):
        calls.append(url)
        if url.startswith(social._V2EX):
            raise HTTPError(url, 429, "hidden-error", {}, None)
        assert token == "test-only" and url == "https://contract.invalid/posts?limit=50"
        return {
            "data": {
                "next": has_more,
                "items": [
                    {
                        "id": 123,
                        "author": {"ref": 345},
                        "heading": "测试",
                        "body": "正文",
                        "link": "https://www.douyin.com/video/123",
                        "time": 1704067200000,
                        "available_at": "2024-01-01T08:00:00+08:00",
                    },
                ],
            }
        }

    monkeypatch.setattr(social, "_get_json", stub)
    result = social.fetch()
    assert len(calls) == 2 and "429" in result["warnings"][0]
    (row,) = result["rows"]
    assert row["sampling"] == sampling and row["source"] == "douyin"
    assert row["text"] == "测试\n正文" and row["available_at"] == NOW
    assert row["published_at"] == "2024-01-01T08:00:00+08:00"
    assert "test-only" not in repr(result) and "hidden-error" not in repr(result)


def test_bad_contract_config_isolated_and_no_token_in_errors(monkeypatch):
    monkeypatch.setattr(social, "_v2ex", lambda node: [])
    monkeypatch.setenv("PRISM_XHS_API_TOKEN", "test-only")
    monkeypatch.setenv("PRISM_XHS_API_URL", "http://bad.invalid/?token=test-only")
    monkeypatch.setenv("PRISM_XHS_API_MAP", '{"scope":"v1"}')
    monkeypatch.setattr(social, "_get_json", lambda *args: pytest.fail("不应发送请求"))
    result = social.fetch()
    assert result["rows"] == [] and "小红书" in result["warnings"][-1]
    assert "test-only" not in repr(result) and "bad.invalid" not in repr(result)


def test_hourly_limit_defers_before_network(monkeypatch):
    monkeypatch.setattr(social, "monotonic", lambda: 10)
    social._V2_REQUESTS.extend([1] * 120)
    monkeypatch.setattr(social, "_get_json", lambda *args: pytest.fail("不应发送请求"))
    result = social.fetch()
    assert result["rows"] == [] and "本进程" in result["warnings"][0]


def test_bearer_header_only_and_no_redirect(monkeypatch):
    class Response(io.BytesIO):
        status = 200
        headers = Message()
        headers["Content-Type"] = "application/json; charset=utf-8"

    class Opener:
        def open(self, request, timeout):
            assert timeout == 12
            assert request.full_url == "https://contract.invalid/posts"
            assert request.unredirected_hdrs["Authorization"] == "Bearer test-only"
            assert "Authorization" not in request.headers
            return Response(b'{"rows":[]}')

    def build(blocker):
        assert blocker().redirect_request(None, None, 302, "", {}, "https://other.invalid") is None
        return Opener()

    monkeypatch.setattr(social, "build_opener", build)
    assert social._get_json("https://contract.invalid/posts", "test-only") == {"rows": []}


def test_csv_to_storage_first_seen_privacy_and_replay(tmp_path):
    from prism.db import Store

    store = Store(tmp_path)
    sample = social.parse_csv(encode(POST))
    assert store.save("social", sample) == 1
    assert store.save("social", sample) == 0
    assert store.posts("2026-12-22T15:29:59+08:00") == []
    (row,) = store.posts(NOW)
    assert row["author_id"] != POST["author_id"] and row["post_id"] != POST["post_id"]
    assert "text" not in row and "remove" not in row["url"]
    assert "离线测试" not in json.dumps(row, ensure_ascii=False)
