"""社交主帖入口。正文和平台内作者标记仅供调用方在内存中分类、去标识化。"""

import csv
import io
import json
import os
import re
from collections import deque
from datetime import datetime
from http.client import HTTPException
from threading import Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..settings import BJT as _BJT
from ..settings import now as _now

_V2EX = "https://www.v2ex.com/api/topics/show.json?node_name="
_V2_SCOPE = "V2EX 股票与投资节点·最近公开主帖 v1"
_V2_REQUESTS = deque()
_V2_LOCK = Lock()
_PLATFORMS = {"xhs": "小红书", "weibo": "微博", "douyin": "抖音", "v2ex": "V2EX"}
_POST_HOSTS = {
    "xhs": {"www.xiaohongshu.com", "xiaohongshu.com", "xhslink.com", "www.xhslink.com"},
    "weibo": {"weibo.com", "www.weibo.com", "weibo.cn", "m.weibo.cn", "m.weibo.com"},
    "douyin": {"www.douyin.com", "douyin.com", "v.douyin.com", "iesdouyin.com", "www.iesdouyin.com"},
    "v2ex": {"www.v2ex.com", "v2ex.com"},
}
_FIELDS = "主帖标识、作者代号、文本（仅内存）、发布时间、首次可得时间、原帖链接、采样方式与范围"
CSV_FIELDS = [
    "platform",
    "post_id",
    "author_id",
    "text",
    "published_at",
    "available_at",
    "source",
    "url",
    "scope",
    "sampling",
]
SOURCES = [
    dict(
        id="xhs",
        name="小红书",
        url="https://openaccount.xiaohongshu.com/docs/scope",
        fields=_FIELDS,
        frequency="按获批范围更新或手动导入",
        access="需获批的数据源或授权 CSV",
        notes="读取笔记权限受限。仅展示获准的统计值与原帖链接，话题热门笔记不能代表平台全量。",
    ),
    dict(
        id="weibo",
        name="微博",
        url="https://openapi.sc.weibo.com/",
        fields=_FIELDS,
        frequency="按合同更新或手动导入",
        access="关键词博文需商业配额或授权 CSV",
        notes="只接收获准的原始博文样本。热搜名次、热词提及数不能替代主帖与独立作者。",
    ),
    dict(
        id="douyin",
        name="抖音",
        url="https://developer.open-douyin.com/forum/bulletin/post/672d828be9f6234d658c8dd2",
        fields=_FIELDS,
        frequency="按获批范围更新或手动导入",
        access="需获批的数据源或授权 CSV",
        notes="移动与网站应用的热点权限有调整。仅使用获准的视频说明或转写，不用热榜推算意向。",
    ),
    dict(
        id="v2ex",
        name="V2EX 中文社区",
        url="https://www.v2ex.com/t/1187622",
        fields=_FIELDS,
        frequency="按本地刷新计划采集最新一页",
        access="公开 v1 API，限本地研究",
        notes="股票、投资节点各一页公开主帖，截断且可能含其他市场。仅留衍生统计和原帖链接，单列观察。",
    ),
]


def _stamp(value) -> datetime:
    """CSV 需带时区。远端 JSON 也支持 10 位秒或 13 位毫秒时间戳。"""
    try:
        if type(value) is int and len(str(value)) in (10, 13):
            return datetime.fromtimestamp(value // 1000 if value >= 10**12 else value, _BJT)
        result = datetime.fromisoformat(str(value).strip())
        if result.tzinfo is not None:
            return result.astimezone(_BJT).replace(microsecond=0)
    except (ValueError, OverflowError, OSError):
        pass
    raise ValueError("时间需含日期、时分与时区，例如 2026-01-10T16:30:00+08:00")


def _identifier(value, name: str) -> str:
    if not isinstance(value, str) and type(value) is not int:
        raise ValueError(f"缺少 {name}")
    value = str(value).strip()
    if not value or len(value) > 200 or re.search(r"^[=+@-]|[\x00-\x1f]", value):
        raise ValueError(f"{name} 为空或格式不合法")
    return value


def _https(value: str):
    if not isinstance(value, str) or re.search(r"[\s\\\x00-\x1f]", value):
        raise ValueError("链接格式不合法")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None:
        raise ValueError("请提供不含凭据的 HTTPS 链接")
    return parts


def _post_url(platform: str, value: str) -> str:
    try:
        parts = _https(value)
        host_ok = parts.hostname in _POST_HOSTS[platform] and parts.port in (None, 443)
        path = parts.path.strip("/")
        listing = path.split("/", 1)[0].lower() in {
            "hot",
            "search",
            "search_result",
            "trending",
            "topic",
            "topics",
            "hotsearch",
            "feed",
            "go",
            "board",
        }
        if not host_ok or listing or path.lower() in ("", "explore", "discovery", "discovery/item"):
            raise ValueError
    except ValueError:
        raise ValueError("请提供对应平台的原帖链接") from None
    # 分享链接可能携带访问令牌、追踪参数或片段，均不入库。
    return urlunsplit(("https", parts.hostname, parts.path, "", ""))


def _row(raw: dict, observed: datetime) -> dict:
    platform = raw.get("platform")
    if platform not in _PLATFORMS or raw.get("source") not in (None, "", platform):
        raise ValueError("platform 与 source 需为相同的平台代码")
    sampling = raw.get("sampling")
    if sampling not in ("keyword", "general", "truncated"):
        raise ValueError("sampling 需为 keyword、general 或 truncated")
    body = raw.get("text")
    if not isinstance(body, str) or not body.strip() or "\x00" in body:
        raise ValueError("缺少有效主帖文本")
    published = _stamp(raw.get("published_at"))
    available = _stamp(raw["available_at"]) if raw.get("available_at") else observed
    if not published <= available <= observed:
        raise ValueError("需满足发布时间 ≤ 首次可得时间 ≤ 采集或导入时间")
    return dict(
        platform=platform,
        post_id=_identifier(raw.get("post_id"), "post_id"),
        author_id=_identifier(raw.get("author_id"), "author_id"),
        text=body.strip(),
        published_at=published.isoformat(),
        available_at=available.isoformat(),
        source=platform,
        url=_post_url(platform, raw.get("url")),
        scope=_identifier(raw.get("scope"), "scope"),
        sampling=sampling,
    )


def parse_csv(text: str) -> list[dict]:
    """整批校验。available_at 留空按本次导入，填写代表有可查的历史留痕。"""
    observed = _now()
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    records = {}
    try:
        if sorted(reader.fieldnames or []) != sorted(CSV_FIELDS):
            raise ValueError("请按社交主帖模板提供列名，避免重复或缺列")
        for raw in reader:
            if None in raw or None in raw.values():
                raise ValueError("列数与表头不一致")
            row = _row(raw, observed)
            key = row["platform"], row["post_id"]
            if records.setdefault(key, row) != row:
                raise ValueError("同平台同一主帖有冲突记录")
    except (csv.Error, ValueError) as exc:
        raise ValueError(f"社交 CSV 第 {max(1, reader.line_num)} 行校验失败，{exc}") from None
    if not records:
        raise ValueError("CSV 中没有社交主帖")
    return list(records.values())


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _LocalLimit(Exception):
    """本进程的频率上限，不代表上游返回错误。"""


def _get_json(url: str, token: str = ""):
    """只发单次 GET，拒绝重定向，避免携带授权头访问另一地址。"""
    request = Request(url, headers={"User-Agent": "AShareResearch/1.0", "Accept": "application/json"})
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with build_opener(_NoRedirect).open(request, timeout=12) as response:
        if response.status != 200 or "json" not in response.headers.get_content_type():
            raise ValueError("未收到 JSON 数据")
        data = response.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("单批响应过大")
    return json.loads(data)


def _v2ex(node: str) -> list[dict]:
    with _V2_LOCK:
        now = monotonic()
        while _V2_REQUESTS and now - _V2_REQUESTS[0] >= 3600:
            _V2_REQUESTS.popleft()
        if len(_V2_REQUESTS) >= 120:
            raise _LocalLimit
        _V2_REQUESTS.append(now)
    payload = _get_json(_V2EX + node)
    observed = _now()
    if not isinstance(payload, list):
        raise ValueError("节点格式异常")
    rows = []
    for item in payload:
        if item.get("deleted"):
            continue
        if item["node"]["name"] != node or type(item["id"]) is not int:
            raise ValueError("节点或主帖标识异常")
        rows.append(
            _row(
                dict(
                    platform="v2ex",
                    post_id=item["id"],
                    author_id=item["member"]["id"],
                    text=item["title"] + "\n" + (item.get("content") or ""),
                    published_at=item["created"],
                    url=f"https://www.v2ex.com/t/{item['id']}",
                    scope=_V2_SCOPE,
                    sampling="truncated",
                ),
                observed,
            )
        )
    return rows


def _at(obj, path: str):
    for part in path.split(".") if path else []:
        obj = obj[part]
    return obj


def _contract(platform: str, url: str, token: str, mapping: str) -> list[dict]:
    """对接已授权的 HTTPS 主帖数据服务。只接受由本机环境指定的服务地址。"""
    parts = _https(url)
    if parts.query or parts.fragment or not token or re.search(r"\s", token):
        raise ValueError("无效的授权配置")
    spec = json.loads(mapping)
    scope = _identifier(spec["scope"], "scope")
    fields = spec.get("fields", {})
    sampling = spec.get("sampling", "truncated")
    if sampling not in ("general", "keyword", "truncated") or not isinstance(fields, dict):
        raise ValueError("无效的采样或字段映射")
    params = urlencode(spec.get("params", {}))
    payload = _get_json(url + ("?" + params if params else ""), token)
    observed = _now()
    items = _at(payload, spec.get("items", "rows"))
    if not isinstance(items, list):
        raise ValueError("无效的主帖列表")
    more = (
        _at(payload, spec["has_more"])
        if "has_more" in spec
        else (isinstance(payload, dict) and payload.get("has_more"))
    )
    if more:
        sampling = "truncated"
    rows = []
    for item in items:
        raw = {
            key: _at(item, fields.get(key, key))
            for key in ("post_id", "author_id", "text", "published_at", "url")
        }
        if "title" in fields:
            raw["text"] = _at(item, fields["title"]) + "\n" + raw["text"]
        raw.update(platform=platform, scope=scope, sampling=sampling)
        rows.append(_row(raw, observed))
    return rows


def fetch() -> dict:
    """单个来源失败时继续独立数据源。错误信息不包含 URL、响应、令牌或正文。"""
    rows, warnings = {}, []

    def collect(name, reader, *args):
        try:
            records = reader(*args)
            if not records:
                warnings.append(f"{name} 本次未返回有效主帖，请检查样本覆盖")
            for row in records:
                rows.setdefault((row["platform"], row["post_id"]), row)
        except _LocalLimit:
            warnings.append(f"{name} 已达到本进程每小时请求上限，本次暂停")
            return 429
        except HTTPError as exc:
            warnings.append(f"{name} 请求失败（HTTP {exc.code}），未重试")
            return exc.code
        except (URLError, OSError, HTTPException):
            warnings.append(f"{name} 网络不可用或超时，本次未更新")
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            warnings.append(f"{name} 配置、字段或时间异常，本批未导入")
        return None

    for node in ("stock", "invest"):
        if collect(f"V2EX · {node}", _v2ex, node) in (401, 403, 429):
            break
    for platform in ("xhs", "weibo", "douyin"):
        prefix = f"PRISM_{platform.upper()}_API_"
        args = [os.getenv(prefix + suffix, "").strip() for suffix in ("URL", "TOKEN", "MAP")]
        if any(args):
            collect(_PLATFORMS[platform], _contract, platform, *args)
    return {"rows": list(rows.values()), "warnings": warnings}
