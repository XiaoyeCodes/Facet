"""Explainable post features and point-in-time social indicators. See docs/sentiment.md."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from statistics import median
from urllib.parse import urlsplit

VERSION = "social-1.0"
AUTHOR_CAP = 3
PLATFORMS = ("xhs", "weibo", "douyin")
BEIJING = timezone(timedelta(hours=8))

# Labels are independent. A post with several bullish labels receives one vote.
_PATTERNS = {
    "fomo": (
        r"(?:怕|担心|唯恐|恐怕|焦虑|害怕|害怕会|担忧).{0,6}(?:踏空|错过|上不了车|来不及上车|买不到)"
        r"|(?:再?不(?:买|上车|进场|入场)).{0,5}(?:踏空|错过|来不及|没机会|晚了)"
        r"|(?:踏空|错过行情).{0,5}(?:焦虑|难受|慌|着急|后悔)|(?<![a-z])fomo(?![a-z])|恐踏空|不想踏空"
    ),
    "panic": (
        r"割肉|恐慌(?:性)?(?:抛售|卖出|抛出|清仓|出逃|减仓)|清仓(?:跑路|逃命|走人)"
        r"|(?:吓|恐慌|害怕|慌了|崩溃|受不了|扛不住|撑不住|被套|怕了|怕跌).{0,10}"
        r"(?:抛|清仓|出逃|卖|跑路|全出|止损)|(?:逃命|跑路)式(?:抛|清仓|卖)"
    ),
    "allin": r"梭哈|梭一把|一把梭(?:了|哈)?|梭了|(?<![a-z])all[-‐—]?in(?![a-z])|押上(?:全部|所有|身家)|倾家荡产买",
    "leverage": (
        r"(?:加|开|上|用|拉满|放大|打满|带)了?(?:点|个|足|[一二两三四五六七八九十\d.]+倍)?杠杆"
        r"|杠杆(?:拉满|加满|买入|炒股)|融资(?:买|加仓|满仓|炒股|上车)"
        r"|(?:借钱|借款|借贷|贷款|配资|抵押房子)(?:来|去|准备)?"
        r"(?:买(?:股|入|a股|票|etf|基金|沪深|中证|上证|$)|入市|梭哈|抄底|炒股|加仓|上车)"
    ),
    "chase": r"追(?:涨|高|板)|打板|扫板|涨停价(?:买|上车)|高位(?:冲入|买入|接盘)",
    "full": r"(?:满|全)仓(?!(?:都|全部)?(?:卖|清|出|减))|仓位(?:加到|打到|打|拉|加)?满|仓位100%",
    "add": r"加仓|补仓|加了仓|补了仓|增持|加码(?:买入|股票)|再买(?:入|一手|一笔|(?:点|些)(?=$|股|a股|基金|etf|沪深|中证|上证))",
}
_SIGNALS = {key: re.compile(value) for key, value in _PATTERNS.items()}
_BULLISH = set(_SIGNALS) - {"panic"}
_A_STOCK = re.compile(
    r"(?<![a-z])a股|大a(?![a-z])|沪深|上证|深证|沪指|深指|深成指|两市|上交所|深交所|北交所|沪市|深市"
    r"|创业板|科创板|中证(?:全指|红利|[a-z]?\d+)|北证50|沪股通|深股通|北向资金"
    r"|(?<![a-z])(?:sh|sz|bj)\d{6}(?!\d)|(?<!\d)\d{6}\.(?:sh|sz|bj)(?![a-z])"
)
_STOCK = re.compile(
    r"股市|股票|炒股|股民|股价|股指|个股|持股|新股|股吧|大盘|涨停|跌停|打板|复牌|停牌"
    r"|牛市|熊市|证券账户|券商|两融|融资融券|龙虎榜|股灾|看盘|选股|抄底|建仓|空仓|清仓|仓位"
    r"|加仓|补仓|加了仓|补了仓|增持|满仓|全仓|追涨|追高|追板|扫板|踏空|割肉|梭哈|一把梭|炒股"
    r"|融资买入|融资加仓|买股|配资|入市|梭一把|梭了|(?<![a-z])all[-‐—]?in(?![a-z])"
    r"|(?:错过|踏上).{0,6}(?:行情|上涨|反弹)|恐慌(?:性)?(?:卖出|抛售|抛出|出逃|减仓)"
)
_OTHER = re.compile(
    r"美股|港股|日股|台股|欧股|美债|纳指|纳斯达克|恒生|标普|恒指|道指|英伟达|特斯拉"
    r"|加密货币|虚拟币|数字货币|币圈|比特币|以太坊|炒币|[a-z]{1,16}币|btc|eth(?![a-z])"
    r"|黄金|白银|原油|贵金属|期货|外汇|房产|买房|扑克|麻将|斗地主|博彩|赌桌|抽卡|彩票|球赛"
    r"|清仓(?:大甩卖|特卖|大促|折扣)|换季清仓|库存清仓|断码清仓"
)
_PROMO = re.compile(
    r"荐股|牛股群|涨停群|扫码|加(?:我|群|微|[v薇威信])(?:信|群|领|聊|带|看|号|[a-z\d]+)"
    r"|带(?:你|大家|粉|学员)(?:一起)?(?:炒股|赚钱|翻倍|吃肉|抓涨停|抓牛股|上车)|跟单群|进群|入群|加群"
    r"|加(?:我)?(?:微信|微[信x]|[v薇](?![a-z]))|联系老师|主页有群|领取牛股|解套群"
    r"|保(?:证收益|本保收益|赚不赔)|稳赚不赔|包赚|内幕票|免费(?:领|送|荐)|点击领取|私信(?:我|领取|拿|发)"
    r"|关注我|开户(?:返|福利|找我|送|低佣)|低佣开户|万[一二三\d.]+免五|付费群|课程报名|培训班"
    r"|(?:做了|做的|自制|开发|上线|推出|分享|发布|推荐).{0,22}(?:看盘|选股|复盘|炒股|股票|盯盘)"
    r".{0,10}(?:软件|网站|工具|app|插件|助手|小程序|平台)"
    r"|(?:看盘|选股|复盘|炒股|股票|盯盘).{0,10}(?:工具|软件|网站|app|插件|助手|小程序).{0,25}"
    r"(?:免费试用|欢迎体验|欢迎试用|下载|公测|欢迎使用)"
)
_NEWS = re.compile(
    r"快讯|新华社|财联社|央视新闻|证券时报|记者(?:报道|获悉)|据.{0,12}(?:报道|消息|透露|称)"
    r"|新闻(?:称|报道|消息|显示|说|:)|有报道称|媒体(?:报道|称)|公告(?:称|显示)|数据显示|机构研报"
)
_REPOST = re.compile(r"^(?:转发(?:微博)?|转载|搬运|原文转自|摘自|原帖|转自|rt@)|//@")
_IRONY = re.compile(r"反讽|说反话|才怪|呵呵|狗头|doge|手动滑稽|开玩笑|笑死|🙃|🤡|[（(]讽刺[）)]")
_THIRD = re.compile(
    r"朋友|同事|邻居|亲戚|同学|有人|网友|别人|他们|她们|老婆|老公|家人|散户|股民|专家|机构|主力|外资|"
    r"大家|你们|你|他|她|据说|听说|听闻|有人说|传言|号召|劝人|建议|推荐|喊话|消息称|教你|告诉我"
    r"|投资者|股友|基金经理|市场普遍|大v|其他人|业内人士|老股民"
)
_INTENT = re.compile(
    r"我|本人|自己|咱|准备|打算|计划|决定|想要?|就要|马上|已经|没忍住"
    r"|刚刚|今天就|明天就|忍不住|直接|赶紧|冲动|打定|又要|必须|干脆|果断|好怕|生怕|担心"
)
_WARNING = re.compile(
    r"千万别|别再|(?:^|请|也|切|劝|先|可|就|都|别|你|人|还|该|再)别|勿|不要|不能|不可|千万不"
    r"|不建议|不推荐|没必要|慎重|谨防|警惕|切忌|避免|远离|严禁|劝阻|劝退|小心|拒绝|禁止|劝大家"
    r"|别(?=梭|满仓|全仓|追|加|再|补仓|怕|借|贷款|融资|杠杆|割肉|卖)"
)
_NEGATION = re.compile(r"不|没|无意|从未|放弃|否认|毫无|拒绝|停止|取消|禁止|杜绝|并非|莫要")
_QUESTION = re.compile(
    r"[?？]|吗$|么$|行不行|可不可以|要不要|能不能|该不该|是否|怎么办|如何|为什么|谁敢|难道|有人吗"
)
_HYPOTHETICAL = re.compile(r"如果|假(?:如|设)|要是|倘若|一旦|万一|除非|模拟盘|纸上交易|举个例子|比如说")
_DISMISS = re.compile(
    r"不行|不可(?:取|以)|不对|不靠谱|是错的|有风险|很危险|太危险|不可能|需(?:要)?谨慎|的风险|是大忌|的后果|的危害"
)
_QUOTES = re.compile(r'“[^“”]*”|「[^「」]*」|『[^『』]*』|"[^"\n]+"|‘[^‘’]*’')
_CLAUSES = re.compile(r"[^,，;；。!！?？、\n]+[?？]?")
_URL = re.compile(r"https?://[a-z0-9./%_?=&#:+\-~]+|www\.[a-z0-9./%_?=&#:+\-~]+")
_MENTION = re.compile(r"@[\w\-\u4e00-\u9fff]+(?=[\s:：,，]|$)")
_NOT_TEXT = re.compile(r"[\W_]+")


def _normalize(text: str) -> str:
    # Keep punctuation through classification, because questions/quotes change intent.
    value = unicodedata.normalize("NFKC", text).casefold()
    value = re.sub(r"[\u200b-\u200f\ufeff]", "", value)
    value = _URL.sub("", value)
    value = _MENTION.sub("@", value)
    return re.sub(r"[^\S\n]+", "", value).strip()


def _clause_labels(clause: str, flags: set[str]) -> set[str]:
    """Guard each match separately so a local negation need not veto a different clause."""
    if _OTHER.search(clause) or _NEWS.search(clause):
        return set()
    if _QUESTION.search(clause):
        flags.add("question")
        return set()
    if _HYPOTHETICAL.search(clause):
        flags.add("conditional")
        return set()

    labels = set()
    for label, pattern in _SIGNALS.items():
        for match in pattern.finditer(clause):
            prefix = clause[max(0, match.start() - 32) : match.start()]
            suffix = clause[match.end() : match.end() + 10]
            if _WARNING.search(prefix) or _DISMISS.search(suffix):
                flags.add("warning")
                continue
            # Keep negating "不怕踏空", but do not reject "忍不住想追涨".
            local = re.sub(r"忍不住|没忍住|等不及|不得不|扛不住|受不了", "", prefix[-12:])
            if _NEGATION.search(local) or (
                label == "panic" and re.search(r"不敢|不愿|不想|没卖|没抛", match.group())
            ):
                flags.add("negated")
                continue
            if _THIRD.search(prefix):
                flags.add("reported")
                continue
            personal = _INTENT.search(prefix) or re.match(r"了|过了|一把了", suffix)
            # First-person subject is often omitted in Chinese.
            if personal or label == "fomo" or re.match(r"吓|扛不住|撑不住|受不了|慌了", match.group()):
                labels.add(label)
                break
            else:
                flags.add("uncertain")
    return labels


def classify(text: str) -> dict:
    """Return a non-textual, JSON-ready feature record without retaining the input."""
    if not isinstance(text, str):
        raise TypeError("帖子正文必须是字符串")
    normalized = _normalize(text)
    core = _NOT_TEXT.sub("", normalized)
    digest = hashlib.sha256(core.encode("utf-8")).hexdigest()
    explicit = bool(_A_STOCK.search(normalized))
    foreign = bool(_OTHER.search(normalized))
    leveraged = "杠杆" in normalized and bool(_SIGNALS["leverage"].search(normalized))
    stock = explicit or (not foreign and (leveraged or bool(_STOCK.search(normalized))))
    flags: set[str] = set()
    labels: set[str] = set()
    for flag, pattern in (
        ("marketing", _PROMO),
        ("repost", _REPOST),
        ("news", _NEWS),
        ("sarcasm", _IRONY),
        ("quoted", _QUOTES),
        ("warning", _WARNING),
    ):
        if pattern.search(normalized):
            flags.add(flag)
    if foreign:
        flags.add("other_market")
    if stock and not explicit:
        flags.add("market_unspecified")

    if core and not flags.intersection({"marketing", "repost", "sarcasm"}):
        body = _QUOTES.sub("", normalized)
        body = re.sub(r"但是|然而|可是|不过|但我|而我", lambda m: "," + m[0], body)
        # Join an immediately preceding condition / reported-speech cue to its complement.
        body = re.sub(r"((?:如果|要是|假如|假设|倘若|一旦|万一|除非)[^,;。!?\n]{0,48}),", r"\1", body)
        body = re.sub(r"((?:朋友|同事|网友|有人|投资者|股民)(?:说|表示|称)),", r"\1", body)
        body = re.sub(
            r"(恐慌|吓坏了|吓死我了|扛不住了?|慌了),(?=(?:我)?(?:想|准备|赶紧|决定|已经|要))",
            r"\1",
            body,
        )
        for clause in _CLAUSES.findall(body):
            # A separate personal comment may accompany a headline or foreign-market quote.
            if "news" in flags and not re.search(r"我|本人|咱", clause):
                continue
            if foreign and not _A_STOCK.search(clause):
                continue
            labels.update(_clause_labels(clause, flags))
    if not core:
        reason = "empty"
    elif "marketing" in flags:
        reason = "marketing"
    elif "repost" in flags:
        reason = "repost"
    elif "news" in flags and not labels:
        reason = "news"
    elif not stock:
        reason = "off_topic"
    else:
        reason = ""
    if reason:
        labels.clear()
    priority = (
        "sarcasm",
        "warning",
        "negated",
        "reported",
        "question",
        "conditional",
        "quoted",
        "uncertain",
    )
    kind = reason or ("personal" if labels else next((f for f in priority if f in flags), "discussion"))
    return {
        "version": VERSION,
        "digest": digest,
        "long_copy": len(core) >= 30,
        "stock": stock,
        "eligible": not reason,
        "kind": kind,
        "reason": reason,
        "flags": sorted(flags),
        "labels": sorted(labels),
        **{label: label in labels for label in _SIGNALS},
    }


def _local_time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("帖子时间需标明时区")
    return stamp.astimezone(BEIJING)


def _batches(posts: list[dict], days: list[str]) -> dict:
    """Place arrivals on the exchange calendar. Never write a late observation back."""
    # If the supplied calendar starts on a Monday, the preceding weekend
    # unambiguously belongs to that session. Do not infer older holidays.
    left = date.fromisoformat(days[0])
    if left.weekday() == 0:
        left -= timedelta(days=2)
    start = left.isoformat()
    unique = {}
    for p in posts:
        published = _local_time(p["published_at"])
        available = _local_time(p["available_at"])
        if available < published:
            raise ValueError("帖子首次可得时间早于发布时间")
        if p["platform"] not in (*PLATFORMS, "v2ex") or p["sampling"] not in (
            "keyword",
            "general",
            "truncated",
        ):
            raise ValueError("未知平台或采样方式")
        key = (p["platform"], str(p["post_id"]))
        order = (available, published, key)
        if key not in unique or order < unique[key][0]:
            unique[key] = (order, p)

    batches = defaultdict(lambda: defaultdict(list))
    for (available, published, _), p in sorted(unique.values(), key=lambda pair: pair[0]):
        first_seen = available.date().isoformat()
        pub = published.date().isoformat()
        if not start <= first_seen <= days[-1]:
            continue
        i = bisect_left(days, first_seen)
        late = pub < start or bisect_left(days, pub) < i
        # A truncated feed only supports a snapshot of newly observed posts.
        snapshot = p["platform"] == "v2ex" or p["sampling"] == "truncated"
        batches[i][p["platform"]].append((p, available.isoformat(), late, snapshot))
    return batches


def _percent(a: int, b: int) -> float | None:
    return 100 * a / b if b else None


def _rank(x: float, past: list) -> float:
    return 100 * (sum(v < x for v in past) + 0.5 * past.count(x)) / len(past)


def _growth(x: int, past: list) -> float | None:
    baseline = median(past)
    return 100 * (x / baseline - 1) if baseline else None


def _proof(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and bool(parts.hostname) and parts.username is None
    except ValueError:
        return False


def _common(day: str, platform: str) -> dict:
    return dict(
        date=day,
        platform=platform,
        version=VERSION,
        cutoff_at=day + "T23:59:59+08:00",
        stock_share=None,
        score=None,
        speed=None,
        score_change=None,
        extreme=None,
        volume_change=None,
        author_change=None,
        volume_rank=None,
        allin_rank=None,
        coverage=0,
        contributors=[],
        reason="",
        history_days=0,
        new_authors=None,
        day_change=None,
        jump_score=None,
        new_author_rank=None,
    )


@dataclass
class _Session:
    index: int
    regime: tuple
    row: dict
    authors: set
    copies: set
    certified: bool


def _summarize(batch: list, platform: str, i: int, days: list[str], history: deque) -> tuple:
    """For one platform/session, count distinct eligible posts before ranking."""
    row = _common(days[i], platform)
    usable = [p for p, _, late, snapshot in batch if not late or snapshot]
    metadata = usable or [p for p, *_ in batch]
    modes = {p["sampling"] for p in metadata}
    scopes = {p["scope"].strip() for p in metadata}
    sources = {p["source"] for p in metadata}
    row.update(
        source=" / ".join(sorted(sources)),
        scope=" / ".join(sorted(scopes)),
        sampling=next(iter(modes)) if len(modes) == 1 else "mixed",
        raw_count=len(batch),
        late_count=sum(late for _, _, late, _ in batch),
        available_at=batch[-1][1],
        truncated=platform == "v2ex" or "truncated" in modes,
    )
    if not usable:
        row["reason"] = "仅有迟到样本，未回填历史"
    elif len(scopes) != 1 or len(sources) != 1 or len(modes) != 1 or not row["scope"]:
        row["reason"] = "采样范围不明或同日混用多个口径"
    elif row["truncated"]:
        row["reason"] = "截断样本，仅展示首次可见日的新增批次"

    # A changed scope starts a new series, even if the old name is later reused.
    regime = (row["sampling"], row["scope"], row["source"])
    if usable and history and history[-1].regime != regime:
        history.clear()
    copied = set().union(*(entry.copies for entry in history if i - entry.index <= 5))
    seen = set()
    long_copies = set()
    excluded = Counter()
    excluded["late"] = len(batch) - len(usable)
    flags = Counter()
    per_author = Counter()
    authors = set()
    proof = []
    hits = Counter()
    count = sample_count = 0
    for p in usable:
        feature = p["features"]
        if feature.get("version") != VERSION:
            excluded["other_version"] += 1
            continue
        flags.update(feature["flags"])
        if not feature["eligible"] and feature["reason"] != "off_topic":
            excluded[feature["reason"]] += 1
            continue
        if platform == "v2ex" and "market_unspecified" in feature["flags"]:
            excluded["market_unspecified"] += 1
            continue
        author = p["author_id"]
        fingerprint = feature["digest"]
        if not author:
            excluded["missing_author"] += 1
        elif fingerprint in seen or fingerprint in copied:
            excluded["duplicate"] += 1
        elif per_author[author] >= AUTHOR_CAP:
            excluded["author_cap"] += 1
        else:
            per_author[author] += 1
            seen.add(fingerprint)
            if feature["long_copy"]:
                long_copies.add(fingerprint)
            sample_count += 1
            if not feature["eligible"]:
                continue
            count += 1
            authors.add(author)
            labels = feature["labels"]
            hits.update(labels)
            if _BULLISH.intersection(labels):
                hits["aggressive"] += 1
            if _proof(p["url"]):
                proof.append((not bool(labels), p["url"]))

    rates = {key: _percent(hits[key], count) for key in (*_SIGNALS, "aggressive")}
    row.update(
        **rates,
        net=_percent(hits["aggressive"] - hits["panic"], count),
        count=count,
        sample_count=sample_count,
        authors=len(authors),
        hits=dict(hits),
        excluded=dict(+excluded),
        flags=dict(flags),
        evidence=list(dict.fromkeys(url for _, url in sorted(proof, key=lambda p: p[0])))[:3],
    )
    if excluded["other_version"]:
        row["reason"] = "分类版本不一致，暂停比较"
    if not row["reason"] and row["sampling"] == "general" and sample_count > count:
        row["stock_share"] = _percent(count, sample_count)
    if history and count and usable:
        known = set().union(*(entry.authors for entry in history))
        row["new_authors"] = len(authors - known)
    if not usable:
        row.update(count=None, sample_count=None, authors=None)
    return row, regime, authors, long_copies


def _changes(row: dict, previous: dict | None) -> None:
    if row["score"] is None:
        return
    row["extreme"] = row["score"] <= 10 or row["score"] >= 90
    if previous and previous["score"] is not None:
        row["speed"] = row["score_change"] = row["score"] - previous["score"]


def _platform_row(batch, platform, i, days, history, window, min_posts, min_days) -> dict:
    while history and history[0].index < i - window:
        history.popleft()
    row, regime, authors, copies = _summarize(batch, platform, i, days, history)
    # Retain the raw eligible measure even during warm-up, but never an incomplete sample.
    certified = not row["reason"] and row["count"] >= min_posts
    past = [entry.row for entry in history if entry.certified]
    # A level and a sudden increase are different hypotheses. Only compare
    # adjacent sessions from the same sampling regime, never bridge a gap.
    if certified and history and history[-1].certified and history[-1].index == i - 1:
        growth = 100 * (row["count"] / history[-1].row["count"] - 1)
        row["day_change"] = growth
        changes = [abs(r["day_change"]) for r in past if r["day_change"] is not None]
        if len(changes) >= min_days:
            sign = (growth > 0) - (growth < 0)
            row["jump_score"] = 50 + 0.5 * sign * _rank(abs(growth), changes)
    history_authors = [r["new_authors"] for r in past if r["new_authors"] is not None]
    if certified and row["new_authors"] is not None and len(history_authors) >= min_days:
        row["new_author_rank"] = _rank(row["new_authors"], history_authors)
    row["history_days"] = len(past)
    if not row["reason"]:
        if not certified:
            row["reason"] = f"有效股票讨论不足 {min_posts} 条"
        elif len(past) < min_days:
            row["reason"] = f"同口径有效历史不足 {min_days} 个交易日"
        else:
            volumes = [p["count"] for p in past]
            row.update(
                volume_change=_growth(row["count"], volumes),
                author_change=_growth(row["authors"], [p["authors"] for p in past]),
                volume_rank=_rank(row["count"], volumes),
                allin_rank=_rank(row["allin"], [p["allin"] for p in past]),
                score=_rank(row["net"], [p["net"] for p in past]),
                coverage=1,
            )
            _changes(row, history[-1].row if history[-1].index == i - 1 else None)
    if row["sample_count"]:
        history.append(_Session(i, regime, row, authors, copies, certified))
    return row


def _broad(rows: list[dict], previous: dict | None, weights: dict, min_platforms: int) -> dict:
    row = _common(rows[0]["date"], "broad")
    observed = [p for p in rows if not p["truncated"] and weights.get(p["platform"], 0) > 0]
    ready = [p for p in observed if p["score"] is not None]
    enough = len(ready) >= min_platforms
    included = ready if enough else observed
    codes = [p["platform"] for p in ready]
    prior = set(previous["available_platforms"]) if previous else set()
    row.update(
        scope="各平台独立样本",
        source="broad",
        sampling="composite",
        truncated=False,
        coverage=len(ready),
        available_platforms=codes,
        missing_platforms=[p for p, w in weights.items() if w and p not in codes],
        added_platforms=sorted(set(codes) - prior) if previous else [],
        lost_platforms=sorted(prior - set(codes)) if previous else [],
        history_days=min((p["history_days"] for p in included), default=0),
        available_at=max((p["available_at"] for p in included), default=None),
        evidence=[p["evidence"][0] for p in included if p["evidence"]][:3],
        flags={},
        excluded={},
        hits={},
        common_change=None,
        coverage_effect=None,
        **{k: None for k in (*_SIGNALS, "aggressive", "net")},
    )
    for name in ("count", "authors", "sample_count", "raw_count", "late_count"):
        values = [p[name] for p in included if p[name] is not None]
        row[name] = sum(values) if values else None
    for name in ("flags", "excluded", "hits"):
        totals = Counter()
        for p in included:
            totals.update(p[name])
        row[name] = dict(totals)
    if included and all(p["new_authors"] is not None for p in included):
        row["new_authors"] = sum(p["new_authors"] for p in included)
    if not enough:
        row["reason"] = f"可评分平台 {len(ready)} 个，至少需要 {min_platforms} 个"
        return row

    denominator = math.fsum(weights[p] for p in codes)
    for p in ready:
        code = p["platform"]
        weight = weights[code] / denominator
        row["contributors"].append(
            dict(
                platform=code,
                weight=weight,
                score=p["score"],
                contribution=weight * p["score"],
                count=p["count"],
                volume_rank=p["volume_rank"],
                allin_rank=p["allin_rank"],
            )
        )
    for key in (
        *_SIGNALS,
        "aggressive",
        "net",
        "score",
        "volume_change",
        "author_change",
        "volume_rank",
        "allin_rank",
    ):
        values = [p[key] for p in ready]
        average = math.fsum(c["weight"] * x for c, x in zip(row["contributors"], values))
        # Keep rounding noise such as 100.00000000000001 out of downstream range filters.
        row[key] = min(max(values), max(min(values), average))
    _changes(row, previous)
    if row["score_change"] is not None:
        before = {c["platform"]: c["score"] for c in previous["contributors"]}
        shared = [c for c in row["contributors"] if c["platform"] in before]
        if shared:
            total = math.fsum(weights[c["platform"]] for c in shared)
            row["common_change"] = math.fsum(
                weights[c["platform"]] / total * (c["score"] - before[c["platform"]]) for c in shared
            )
            row["coverage_effect"] = row["score_change"] - row["common_change"]
    return row


def aggregate(
    posts: list[dict],
    days: list[str],
    *,
    window=60,
    min_posts=10,
    min_days=20,
    min_platforms=2,
    weights=None,
) -> list[dict]:
    """Compute per-platform rows and one broad row per observed exchange session.

    The caller supplies the complete ascending calendar, and filters to its as-of
    instant before calling. No scores, volumes or prices are carried over gaps.
    """
    for key, n in (
        ("window", window),
        ("min_posts", min_posts),
        ("min_days", min_days),
        ("min_platforms", min_platforms),
    ):
        if type(n) is not int or n < 1:
            raise ValueError(f"{key} 必须为正整数")
    if min_days > window:
        raise ValueError("最少有效历史天数不能超过回看窗口")
    if any(
        date.fromisoformat(d).isoformat() != d or (i and d <= days[i - 1]) for i, d in enumerate(days)
    ):
        raise ValueError("交易日须采用 YYYY-MM-DD 格式，升序且不重复")
    if not days or not posts:
        return []
    if weights is None:
        weights = dict.fromkeys(PLATFORMS, 1)
    active = {p: float(weights.get(p, 0)) for p in PLATFORMS}
    if any(not math.isfinite(w) or w < 0 for w in active.values()) or not math.isfinite(
        sum(active.values())
    ):
        raise ValueError("平台权重须为有限非负数")

    result = []
    histories = defaultdict(deque)
    last_index, previous = None, None
    for i, platforms in sorted(_batches(posts, days).items()):
        rows = [
            _platform_row(platforms[p], p, i, days, histories[p], window, min_posts, min_days)
            for p in (*PLATFORMS, "v2ex")
            if p in platforms
        ]
        previous = _broad(rows, previous if last_index == i - 1 else None, active, min_platforms)
        last_index = i
        result.extend(rows)
        result.append(previous)
    return result
