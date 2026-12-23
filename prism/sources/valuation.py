"""中证指数官网公开的日行情、滚动 PE 及 PB 快照。口径见 docs/valuation-sources.md。"""

from __future__ import annotations

import io
import json
import math
import re
import threading
from bisect import bisect_left, bisect_right
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

import exchange_calendars as xcals
import requests
from pypdf import PdfReader

from ..settings import HOME
from .market import _calendar_month

_CN = timezone(timedelta(hours=8))
_CALENDAR_LOCK = threading.Lock()
_HOME = "https://www.csindex.com.cn/"
_HISTORY = _HOME + "csindex-home/perf/index-perf"
_SNAPSHOT = _HOME + "csindex-home/data-service/indexValuation"
_SHEET = "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/"
# 名称、可用行情的起点、正式发布日期。基日与发布日期不一定相同。
_INDICES = {
    "000300": ("沪深300", date(2004, 12, 31), date(2005, 4, 8)),
    "000905": ("中证500", date(2005, 1, 4), date(2007, 1, 15)),
    "000852": ("中证1000", date(2005, 1, 4), date(2014, 10, 17)),
    "000001": ("上证指数", date(2000, 7, 3), date(1991, 7, 15)),
}
SOURCES = [
    dict(
        id="csindex",
        name="中证指数有限公司",
        url=_HOME,
        fields="收盘（点）、成交量（股）、成交额（元）、滚动市盈率和市净率（倍）",
        frequency="交易日收盘后。市净率按快照留存，中证1000取月度单张",
        access="官网公开，按法律声明仅限本地非商业研究，未经许可请勿转载",
        notes="指数详情查行情和滚动 PE，每日板块信息查 PB。历史价量按当日 15:15、"
        "估值按下一交易日 09:30 估计可得时间。发布前回算行情延至发布日。"
        "缺失估值不填补，亏损公司处理待核实。",
    ),
]


def _now() -> datetime:
    return datetime.now(_CN).replace(microsecond=0)


class _DataError(ValueError):
    """只携带本地定义的校验提示，不拼接响应正文、网络异常字符串或请求参数。"""


def _reason(exc: Exception) -> str:
    if isinstance(exc, _DataError):
        return str(exc)
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, requests.Timeout):
        return "请求超时"
    return type(exc).__name__


def _read_with_retry(read):
    """同一公开 GET 遇瞬时故障时只重试一次，不重试访问限制、证书或数据错误。"""
    try:
        return read()
    except requests.HTTPError as exc:
        if (
            exc.response is None
            or exc.response.status_code not in (408, 500, 502, 503, 504)
            or exc.response.headers.get("Retry-After")
        ):
            raise
    except (requests.exceptions.SSLError, requests.exceptions.ProxyError):
        raise
    except (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError):
        pass
    sleep(1)
    return read()


@lru_cache(maxsize=1)
def _base_sessions() -> tuple[date, ...]:
    """显式指定起年，避开 exchange_calendars 默认滚动二十年的起点。"""
    calendar = xcals.get_calendar("XSHG", start="2000-01-01")
    return tuple(d.date() for d in calendar.sessions)


def _following_month(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def _month_file(first: date) -> Path:
    return HOME / "szse-calendar" / f"{first:%Y-%m}.json"


def _valid_month(first: date, sessions: tuple[date, ...]) -> bool:
    # 只接受完整月历解析出的、有序、不重复的交易日期。元旦整日休市。
    return (
        bool(sessions)
        and tuple(sorted(set(sessions))) == sessions
        and all(
            d.replace(day=1) == first and d.weekday() < 5 and (d.month, d.day) != (1, 1)
            for d in sessions
        )
    )


@lru_cache(maxsize=1)
def _sessions() -> tuple[date, ...]:
    """看板只读内置日历及连续的已核验月份，不会触发网络请求或写盘。"""
    days = list(_base_sessions())
    while True:
        first = _following_month(days[-1])
        try:
            data = json.loads(_month_file(first).read_text(encoding="utf-8"))
            month = tuple(date.fromisoformat(d) for d in data["sessions"])
            if data["source"] != "szse_calendar" or not _valid_month(first, month):
                break
        except (OSError, KeyError, ValueError, TypeError):
            break
        days.extend(month)
    return tuple(days)


@lru_cache(maxsize=12)
def _month_for_update(first: date, hour: datetime) -> tuple[date, ...]:
    """失败时同一小时内不再逐指数重试。下次刷新仍可恢复。"""
    try:
        return _read_with_retry(lambda: _calendar_month(first.year, first.month, hour.date()))
    except (OSError, KeyError, TypeError, ValueError):
        return ()


def _extend_calendar(last: date, now: datetime, warnings: list[str]) -> tuple[date, ...]:
    """仅更新时调用。临近日历末日时从深交所月历补充，杜绝从周末规则猜测假期。"""
    with _CALENDAR_LOCK:
        days = _sessions()
        # 云端可能从空缓存启动。按需补全至查询月，临近月末时最多再预取一个月。
        limit = _following_month(last)
        while last + timedelta(days=7) >= days[-1]:
            first = _following_month(days[-1])
            if first > limit:
                break
            month = _month_for_update(first, now.replace(minute=0, second=0, microsecond=0))
            if not _valid_month(first, month):
                break
            target = _month_file(first)
            payload = dict(
                source="szse_calendar", seen=now.isoformat(), sessions=[d.isoformat() for d in month]
            )
            try:
                target.parent.mkdir(exist_ok=True, parents=True)
                with NamedTemporaryFile(
                    "w", encoding="utf-8", dir=target.parent, delete_on_close=False
                ) as fp:
                    json.dump(payload, fp)
                    fp.close()
                    Path(fp.name).replace(target)
            except OSError:
                warnings.append(f"无法保存 {first:%Y-%m} 深交所交易日历，沿用本地记录。")
                break
            _sessions.cache_clear()
            days = _sessions()
            if days[-1] < first:
                break
        return days


def _when(day: date, clock: time) -> str:
    return datetime.combine(day, clock, tzinfo=_CN).isoformat()


def _next_open(day: date) -> str | None:
    days = _sessions()
    i = bisect_right(days, day)
    return _when(days[i], time(9, 30)) if i < len(days) else None


def _number(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if math.isfinite(x) and x > 0 else None


def _zero(value) -> bool:
    try:
        return float(value) == 0
    except (TypeError, ValueError, OverflowError):
        return False


def _download(url: str, params: dict | None = None) -> requests.Response:
    # 官网公开下载入口。拒绝登录跳转，不附带令牌、私有凭据或浏览器会话。
    def read():
        response = requests.get(url, params=params, timeout=(4, 12), allow_redirects=False)
        response.raise_for_status()
        if response.status_code != 200:
            raise _DataError("响应并非公开数据")
        return response

    return _read_with_retry(read)


def _data(url: str, params: dict | None = None):
    body = _download(url, params).json()
    if not isinstance(body, dict) or str(body.get("code")) != "200" or body.get("success") is False:
        raise _DataError("中证未返回成功状态")
    return body["data"]


def _row(code: str, day: date, series: str, value: float, available: str) -> dict:
    return dict(
        series=series,
        code=code,
        date=day.isoformat(),
        value=value,
        source="csindex",
        url=_HOME,
        available_at=available,
    )


def _history(code: str, days: tuple[date, ...], warnings: list[str]) -> list[dict]:
    payload = _data(
        _HISTORY,
        {
            "indexCode": code,
            "startDate": days[0].strftime("%Y%m%d"),
            "endDate": days[-1].strftime("%Y%m%d"),
        },
    )
    if not isinstance(payload, list):
        raise _DataError("行情结构不符")
    calendar = {d.strftime("%Y%m%d"): d for d in days}
    valid = {}
    conflicts = set()
    invalid = 0
    for item in payload:
        if not isinstance(item, dict) or item.get("indexCode") != code:
            invalid += 1
            continue
        day = calendar.get(str(item.get("tradeDate")))
        if day is None:
            continue  # 含节假日补值或查询区间以外的数据
        values = tuple(_number(item.get(k)) for k in ("close", "tradingVol", "tradingValue", "peg"))
        # 零成交的整行属于补值。单字段异常则隔离该字段，保留可信收盘。
        close, volume, amount, _ = values
        if (
            not close
            or _zero(item.get("tradingVol"))
            or _zero(item.get("tradingValue"))
            or (not volume and not amount)
        ):
            invalid += 1
            continue
        if day in valid and valid[day] != values:
            conflicts.add(day)
        valid[day] = values
    for day in conflicts:
        del valid[day]
    if invalid:
        warnings.append(f"{code} 略过 {invalid} 条无效或零成交记录。")
    if conflicts:
        warnings.append(f"{code} 略过 {len(conflicts)} 个互相冲突的交易日。")
    if not valid:
        warnings.append(f"{code} 区间内没有可用行情。")
        return []
    ordered = sorted(valid)
    # 官网更新较晚时，成功响应可能只有重叠窗口中的旧行情。
    if ordered[-1] < days[-1]:
        warnings.append(f"{code} 本次行情只到 {ordered[-1]}，尚未取得 {days[-1]} 的有效收盘。")
    # 查询起日早于有效数据时，官网可能把首个交易日复制到请求首日。
    if len(ordered) > 1 and ordered[0] == days[0] and valid[ordered[0]] == valid[ordered[1]]:
        del valid[ordered[0]]
        warnings.append(f"{code} 忽略查询起日的重复补值。")
    launch = _INDICES[code][2]
    rows, missing_volume, missing_amount = [], [], []
    for day in sorted(valid):
        close, volume, amount, pe = valid[day]
        published = _when(max(day, launch), time(15, 15))
        # 源成交金额以亿元发布，精度为 0.01 亿元。转换单位不提高精度。
        rows.append(_row(code, day, "close", close, published))
        if volume and volume.is_integer():
            rows.append(_row(code, day, "volume", volume, published))
        else:
            missing_volume.append(day)
        if amount and math.isfinite(yuan := float(Decimal(str(amount)) * 100_000_000)):
            rows.append(_row(code, day, "amount", yuan, published))
        else:
            missing_amount.append(day)
        if pe and day >= launch:
            if available := _next_open(day):
                rows.append(_row(code, day, "pe", pe, available))
            else:
                warnings.append(f"{code} 交易日历未覆盖 {day} 之后的估值可得日。")
    for name, missing in (("成交量", missing_volume), ("成交额", missing_amount)):
        if missing:
            warnings.append(f"{code} {missing[0]} 起共 {len(missing)} 日{name}异常，仅留其他有效字段。")
    return rows


def _snapshot(code: str, days: tuple[date, ...], history: list[dict]) -> list[dict]:
    data = _data(_SNAPSHOT)
    name = _INDICES[code][0]
    matches = [v for v in data["indexValuations"] if v.get("indexName") == name]
    if len(matches) != 1 or matches[0]["tradeDate"] != data["tradeDate"]:
        raise _DataError("快照标的或日期不符")
    snapshot = matches[0]
    day = date.fromisoformat(snapshot["tradeDate"])
    if day not in days:
        return []
    pe = {row["date"]: row["value"] for row in history if row["series"] == "pe"}
    if day.isoformat() in pe and pe[day.isoformat()] != _number(snapshot.get("peg")):
        raise _DataError("当日滚动市盈率不一致")
    available = _next_open(day)
    if not available or not (pb := _number(snapshot.get("pb"))):
        raise _DataError("市净率或可得日期缺失")
    result = [_row(code, day, "pb", pb, available)]
    # 官网另列“去年底”。只在同日 PE 可核对时留存，最早可见日仍按本次披露。
    i = bisect_left(days, date(day.year, 1, 1))
    if i > 0 and (previous := _number(snapshot.get("pbLastYear"))):
        prior = days[i - 1]
        prior_pe = _number(snapshot.get("pegLastYear"))
        if prior_pe and pe.get(prior.isoformat()) == prior_pe:
            result.insert(0, _row(code, prior, "pb", previous, available))
    return result


def _read_sheet(code: str, text: str) -> tuple[date, float, float]:
    # 按布局取同一行。纯文本模式可能把 PB 与下一栏的“3年年化”拼在一起。
    date_match = re.match(r"\s*(\d{4})年(\d{1,2})月(\d{1,2})日", text)
    id_match = re.search(r"指数代码\s+(\d{6})\b", text)
    pe = re.search(r"滚动市盈率[ \t]+([\d.]+)[ \t]*$", text, re.M)
    pb = re.search(r"市净率[ \t]+([\d.]+)[ \t]*$", text, re.M)
    if not date_match or not id_match or id_match[1] != code or not pe or not pb:
        raise _DataError("指数单张版式或代码发生变化")
    day = date(*map(int, date_match.groups()))
    if not _number(pe[1]) or not _number(pb[1]):
        raise _DataError("指数单张估值缺失")
    return day, float(pe[1]), float(pb[1])


def _monthly(code: str, days: tuple[date, ...], history: list[dict]) -> list[dict]:
    response = _download(f"{_SHEET}{code}factsheet.pdf")
    pdf = PdfReader(io.BytesIO(response.content))
    try:
        text = pdf.pages[0].extract_text(extraction_mode="layout")
    finally:
        pdf.close()
    day, pe, pb = _read_sheet(code, text)
    if day not in days:
        return []
    peer = next((v for v in history if v["series"] == "pe" and v["date"] == day.isoformat()), None)
    if peer and peer["value"] != pe:
        raise _DataError("指数单张和当日滚动市盈率不一致")
    # 月末数据常在次月才上传。缺少文件上传时间则以实际观察时间为下限。
    stamp = response.headers.get("Last-Modified")
    try:
        modified = parsedate_to_datetime(stamp) if stamp else None
    except (TypeError, ValueError, OverflowError):
        modified = None
    observed = modified.astimezone(_CN) if modified and modified.tzinfo else _now()
    next_day = _next_open(day)
    if not next_day or observed.date() < day:
        raise _DataError("单张日期异常或缺少下一交易日")
    return [_row(code, day, "pb", pb, max(observed.isoformat(), next_day))]


def fetch(code: str, start: str, end: str) -> dict:
    """获取闭区间内的数据。行情和 PB 独立读取，一方失败时保留另一方。"""
    if code not in _INDICES:
        raise ValueError("未知指数代码，请使用 " + "、".join(_INDICES))
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or first.isoformat() != start or last.isoformat() != end:
        raise ValueError("请使用 YYYY-MM-DD 日期，起日不得晚于结束日")
    now = _now()
    first = max(first, _INDICES[code][1])
    last = min(last, now.date() - timedelta(days=int(now.time() < time(15, 15))))
    warnings: list[str] = []
    result = {"rows": [], "warnings": warnings}
    sessions = _extend_calendar(last, now, warnings) if first <= last else _sessions()
    if last > sessions[-1]:
        warnings.append(f"交易日历只确认到 {sessions[-1]}，等待深交所月历或更新 exchange_calendars。")
    days = sessions[bisect_left(sessions, first) : bisect_right(sessions, last)]
    if not days:
        warnings.append(f"{code} 查询区间内没有已收盘且可核验的交易日。")
        return result
    rows = result["rows"]
    try:
        rows.extend(_history(code, days, warnings))
    except (ValueError, KeyError, TypeError, requests.RequestException) as exc:
        warnings.append(f"{code} 中证历史行情读取失败（{_reason(exc)}），保留已有记录。")
    try:
        read_pb = _monthly if code == "000852" else _snapshot
        rows.extend(read_pb(code, days, rows))
    except Exception as exc:
        # pypdf 的损坏文件、版式变化和 HTTP 故障均不能撤销已读到的行情。
        warnings.append(f"{code} 中证市净率快照读取失败（{_reason(exc)}），保留其余字段。")
    rows.sort(key=lambda row: row["date"])
    return result
