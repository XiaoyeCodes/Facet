"""李大霄公开观点。公开列表只发现待核验内容，方向仅来自有出处的逐条标注。"""

import csv
import io
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import requests
from bs4 import BeautifulSoup

_BJT = timezone(timedelta(hours=8))
_PROFILE = "https://www.sina.cn/media/1645823934"
_CURATED = Path(__file__).resolve().parents[2] / "data" / "opinions_curated.csv"
CSV_FIELDS = [
    "id",
    "source",
    "url",
    "published_at",
    "source_available_at",
    "available_at",
    "kind",
    "summary",
    "scope",
    "horizon",
    "condition",
    "timestamp",
    "direction",
    "verified",
    "reason",
    "related_urls",
]
SOURCES = [
    dict(
        id="sina_li",
        name="李大霄本人微博 · 新浪新闻公开页",
        url=_PROFILE,
        fields="帖子标识、链接、北京时间（分钟）、来源类型、复核状态",
        frequency="刷新时读最近一页，按链接增量去重",
        access="免登录公开列表，单页截断，可能有置顶帖",
        notes="仅作本地研究。只留衍生标签和链接。自动发现不打分，视频题名、开播通知不作方向证据。",
    ),
    dict(
        id="sina_finance_li",
        name="新浪财经 · 发言、署名文章与采访",
        url="https://finance.sina.com.cn/stock/marketresearch/2024-09-26/doc-incqnmew8735650.shtml",
        fields="页面时间、来源链接、观点摘要、范围、期限、条件、方向、相关转载",
        frequency="逐条核验后随 CSV 增补",
        access="公开页面抽样，非完整历史",
        notes="本人表述与媒体引述分列。仅留链接与自行归纳的标注，未取得正文、影音再分发授权。",
    ),
    dict(
        id="sina_live_li",
        name="新浪财经直播 · 李大霄回放",
        url="https://rl.cj.sina.cn/imeeting/hyt/detail/44094",
        fields="回放链接、节目时间、片段位置、文字佐证",
        frequency="核对回放后按场次补录",
        access="公开回放，历史可用性依节目而异",
        notes="同场回放随文字记录保存为相关链接，不另计事件。没有片段定位的纯视频不参与方向计算。",
    ),
]


def _now() -> datetime:
    return datetime.now(_BJT).replace(microsecond=0)


def _instant(value: str) -> datetime:
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?(?:Z|[+-]\d{2}:?\d{2})", value):
            raise ValueError
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is not None and not stamp.microsecond:
            return stamp.astimezone(_BJT)
    except (ValueError, OverflowError):
        pass
    raise ValueError("时间需精确到秒或分钟并注明时区，例如 2026-01-10T16:30:00+08:00")


def _link(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.port not in (None, 443)
        or re.search(r"[\s|\\\x00-\x1f]", url)
        or len(url) > 2048
        or any(
            k.lower() in {"access_token", "token", "xsec_token", "api_key"}
            for k, _ in parse_qsl(parts.query)
        )
    ):
        raise ValueError("请提供无凭据的 HTTPS 原文链接")
    if parts.hostname in ("sina.cn", "www.sina.cn") and re.fullmatch(
        r"/(?:news|weibo)/detail/\d+\.html", parts.path
    ):
        return "https://www.sina.cn" + parts.path.replace("/weibo/", "/news/")
    if parts.hostname == "finance.sina.com.cn" and parts.path.endswith(".shtml"):
        return "https://finance.sina.com.cn" + parts.path
    return url


def _parse_record(raw: dict, now: datetime) -> dict:
    if None in raw or any(v is None for v in raw.values()):
        raise ValueError("列数不匹配")
    row = {key: raw.get(key, "").strip() for key in CSV_FIELDS}
    for name in ("id", "source", "kind", "scope", "horizon", "summary", "reason"):
        if not row[name]:
            raise ValueError(f"缺少 {name}")
    for name in ("id", "source", "kind", "scope", "horizon", "summary", "condition", "reason"):
        if len(row[name]) > 500 or re.search(r"^[=+@-]|[\x00-\x1f]", row[name]):
            raise ValueError(f"{name} 过长或含不安全字符")
    row["url"] = _link(row["url"])
    refs = [_link(s.strip()) for s in row["related_urls"].split("|") if s.strip()]
    row["related_urls"] = "|".join(dict.fromkeys(s for s in refs if s != row["url"]))
    published = _instant(row["published_at"])
    # 若只录了 HH:MM，保守取该分钟结束后。明确给了秒数时尊重来源精度。
    minute = bool(re.search(r"[ T]\d{2}:\d{2}(?:Z|[+-])", row["published_at"]))
    evidence = (
        _instant(row["source_available_at"])
        if row["source_available_at"]
        else published + timedelta(minutes=int(minute))
    )
    available = _instant(row["available_at"]) if row["available_at"] else now
    if not published <= evidence <= available <= now:
        raise ValueError("应满足 公开时间 ≤ 来源可得时间 ≤ 首次记录且核验时间 ≤ 当前时间")
    row.update(
        published_at=published.isoformat(),
        source_available_at=evidence.isoformat(),
        available_at=available.isoformat(),
    )
    if row["direction"] not in ("", "-2", "-1", "0", "1", "2"):
        raise ValueError("direction 仅接受 -2、-1、0、1、2 或留空")
    row["direction"] = int(row["direction"]) if row["direction"] else None
    verified = row["verified"].lower()
    if verified not in ("true", "false", "1", "0", "是", "否"):
        raise ValueError("verified 请填 true 或 false")
    row["verified"] = verified in ("true", "1", "是")
    if not row["verified"] and row["direction"] is not None:
        raise ValueError("未核验的方向必须留空")
    if row["timestamp"] and not re.fullmatch(
        r"(?:\d{2,}:)?[0-5]\d:[0-5]\d(?:-(?:\d{2,}:)?[0-5]\d:[0-5]\d)?", row["timestamp"]
    ):
        raise ValueError("视频片段请填 HH:MM:SS 或 HH:MM:SS-HH:MM:SS")
    if "-" in row["timestamp"]:
        start, end = row["timestamp"].split("-")
        if _seconds(end) <= _seconds(start):
            raise ValueError("片段结束时间须晚于开始时间")
    video = any(x in row["kind"] for x in ("视频", "直播", "回放", "音频", "播客"))
    row["eligible"] = bool(
        row["verified"]
        and row["direction"] is not None
        and row["scope"] == "A股"
        and (not video or row["timestamp"])
    )
    row["annotation"] = "逐条标注"
    return row


def _seconds(value: str) -> int:
    return sum(int(v) * 60**i for i, v in enumerate(reversed(value.split(":"))))


def _urls(row: dict) -> set[str]:
    return {row["url"], *filter(None, row.get("related_urls", "").split("|"))}


def parse_csv(text: str) -> list[dict]:
    """导入已获准使用的标注。id 指向发言事件，related_urls 以竖线连接转载。"""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    try:
        fields = reader.fieldnames or []
    except csv.Error as exc:
        raise ValueError("观点 CSV 表头不完整") from exc
    if not fields or len(fields) != len(set(fields)):
        raise ValueError("CSV 缺少表头或有重名列")
    missing = (
        set(CSV_FIELDS)
        - {"source_available_at", "related_urls", "timestamp", "condition"}
        - set(fields)
    )
    if missing:
        raise ValueError("缺少列 " + "、".join(sorted(missing)))
    now = _now()
    by_id, by_url = {}, {}
    try:
        for raw in reader:
            row = _parse_record(raw, now)
            key = row["id"]
            if key in by_id and row == by_id[key]:
                continue
            if key in by_id or any(url in by_url for url in _urls(row)):
                raise ValueError("重复事件或重复出处，请合并同一发言并把转载放入 related_urls")
            by_id[key] = row
            by_url.update(dict.fromkeys(_urls(row), key))
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"观点 CSV 第 {reader.line_num} 行，{exc}") from exc
    return list(by_id.values())


_TOPICS = (
    ("A股", r"A股|沪指|沪深|深交所|上证|中国股市|创业板|科创板"),
    ("港股", r"港股|恒生|香港市场"),
    ("美股", r"美股|纳指|标普|道指"),
    ("韩国股市", r"韩股|韩国股市"),
    ("亚太", r"亚太"),
)
_MARKET = re.compile(
    r"市场|股市|牛市|熊市|稳市|反弹|回落|低点|高点|顶部|底部|悲观|乐观|"
    r"涨跌|大涨|暴跌|蓝筹|核心资产|估值|红利|泡沫|大盘|调整|行情|见底|见顶"
)


def _parse_profile(html: str, now: datetime, known: set[str]) -> tuple[list[dict], dict]:
    page = BeautifulSoup(html, "html.parser")
    links = page.select("a.post-link")
    if not page.title or "李大霄的微博" not in page.title.get_text() or not links:
        raise ValueError("作者页不可用或结构变化")
    rows, seen, dates = [], set(), []
    stats = dict(page_items=len(links), curated_matches=0, skipped=0, malformed=0)
    for link in links:
        author, time, content = (link.select_one(tag) for tag in (".uname", ".time", ".post-text"))
        match = re.fullmatch(r"/news/detail/(\d{10,21})\.html", link.get("href", ""))
        if (
            not match
            or not author
            or author.get_text(strip=True) != "李大霄"
            or not link.select_one(".ava-verify")
            or not time
            or not content
        ):
            stats["malformed"] += 1
            continue
        try:
            stamp = datetime.strptime(time.get_text(strip=True)[:16], "%Y-%m-%d %H:%M").replace(
                tzinfo=_BJT
            )
        except ValueError:
            stats["malformed"] += 1
            continue
        if stamp > now:
            stats["malformed"] += 1
            continue
        dates.append(stamp)
        url = "https://www.sina.cn" + link["href"]
        if url in known:
            stats["curated_matches"] += 1
            continue
        if url in seen:
            stats["skipped"] += 1
            continue
        seen.add(url)
        body = content.get_text(strip=True).replace("\u200b", "")
        video = "微博视频号" in body
        words = re.sub(r"https?://\S+|#[^#]*#", "", body.split("//@")[0]).strip()
        markets = [label for label, regex in _TOPICS if re.search(regex, words, re.I)]
        if not markets and not _MARKET.search(words):
            stats["skipped"] += 1
            continue
        scope = "、".join(markets) or "待核实"
        evidence = stamp + timedelta(minutes=1)
        if evidence > now:
            # 一页通常只有分钟精度，等下一次刷新再纳入刚发布的原帖。
            stats["skipped"] += 1
            continue
        rows.append(
            dict(
                id="wb-" + match[1],
                source="sina_li",
                url=url,
                published_at=stamp.isoformat(),
                source_available_at=evidence.isoformat(),
                available_at=now.isoformat(),
                kind="视频配文" if video else "微博",
                scope=scope,
                horizon="未明",
                summary=f"待核验的{scope if markets else '市场'}话题，原帖需逐条核对。",
                condition="",
                timestamp="",
                direction=None,
                verified=False,
                eligible=False,
                reason="公开列表只用于发现候选。尚未核对语境、转载和视频片段。",
                related_urls="",
                annotation="自动发现",
            )
        )
    if not dates:
        raise ValueError("公开页没有可识别的认证作者及有效发布时间")
    stats.update(latest_post_at=max(dates).isoformat(), candidates=len(rows))
    return rows, stats


def _get_profile() -> str:
    # 单页固定入口。拒绝跟随登录或验证重定向，不请求短链、私有 API 和评论。
    response = requests.get(_PROFILE, timeout=(4, 9), allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"作者页 HTTP {response.status_code}")
    return response.content.decode("utf-8")


def fetch() -> dict:
    curated = parse_csv(_CURATED.read_text(encoding="utf-8-sig"))
    known = {link for row in curated for link in _urls(row)}
    warnings, stats = [], {}
    candidates = []
    try:
        html = _get_profile()
        now = _now()
        candidates, stats = _parse_profile(html, now, known)
        stats["fetched_at"] = now.isoformat()
        if stats["malformed"]:
            warnings.append(f"作者页有 {stats['malformed']} 条无法核对账户或时间，已排除。")
    except (requests.RequestException, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else type(exc).__name__
        warnings.append(f"新浪微博公开页获取失败（{detail}），仅保留已整理样本。")
    rows = sorted(curated + candidates, key=lambda r: r["published_at"], reverse=True)
    stats.update(curated=len(curated), eligible=sum(r["eligible"] for r in rows))
    return {"rows": rows, "warnings": warnings, "stats": stats}
