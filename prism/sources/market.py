"""从交易所、指数公司获取本地研究用的交易情绪输入，不计算评分。"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import threading
from bisect import bisect_left
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from time import monotonic, sleep
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests
from pypdf import PdfReader

_CN = timezone(timedelta(hours=8))
_DAY = timedelta(days=1)
_VIX = "https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
_VIX_LAUNCH = date(2003, 9, 22)
_SSE = "https://www.sse.com.cn/market/othersdata/margin/sum/"
_QUERY = "https://query.sse.com.cn/marketdata/tradedata/queryMargin.do"
_CAL = "https://www.szse.cn/api/report/exchange/onepersistenthour/monthList?month="
_CSI = (
    "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/"
    "researches/files/zh_CN/csiindexdailyreport{:%Y%m%d}.pdf"
)
_INDICES = {"000300": "沪深300", "000905": "中证500", "000852": "中证1000"}
_MAX_REPORTS = 64
_LOCK = threading.RLock()
_HTTP = threading.local()
_STOP_STATUSES = {401, 403, 429}

SOURCES = [
    dict(
        id="csi_daily",
        name="中证指数 · 指数日报",
        url="https://www.csindex.com.cn/",
        fields="沪深300涨、跌、平盘家数和上涨占比（%），沪深300、中证500及中证1000日换手率（%）",
        frequency="每个交易日一份，次日核验",
        access="公开 PDF，仅供本地非商业研究",
        notes="首批至多64个交易日，后续滚动积累。可用时点取次日09:30与文件最后修改时点的较晚者。",
    ),
    dict(
        id="sse_margin",
        name="上交所 · 融资融券汇总",
        url=_SSE,
        fields="信用交易日、沪市融资买入额（元，含ETF等标的）",
        frequency="下一交易日开市前公布",
        access="公开汇总表，仅供本地非商业研究",
        notes="2010-03-31起。按下一交易日09:30可用。只反映沪市融资交易，不等于两市合计或净买入。",
    ),
    dict(
        id="cboe",
        name="Cboe · VIX",
        url="https://www.cboe.com/tradable_products/vix/vix_historical_data",
        fields="美国交易日期、VIX 收盘点数（标普500未来30日隐含波动率，年化百分数）",
        frequency="按 Cboe 日表更新",
        access="个人非商业查看，勿转发或用于派生指数",
        notes="排除2003-09-22发布前的回算值。可用时间按纽约23:00估计，遇纽交所休市则推至其下一交易日23:00。仅作海外参照。",
    ),
    dict(
        id="szse_calendar",
        name="深交所 · 交易日历",
        url="https://www.szse.cn/",
        fields="日期与交易标志",
        frequency="按月查询",
        access="公开日历，仅供本地非商业研究",
        notes="辅助确定近期日报日期和最新一期融资数据的下一交易日，不参与打分。",
    ),
]


def _now() -> datetime:
    return datetime.now(_CN).replace(microsecond=0)


class _SourceError(ValueError):
    """仅携带本模块编写的安全提示，不转发网络异常的原始正文。"""


def _read_with_retry(read, pause):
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
    pause(1)
    return read()


def _get(url: str, referer: str | None = None) -> tuple[bytes, str | None]:
    """只访问固定公开资源，限制等待和响应大小，不自动重试限制或跳转。"""
    if not hasattr(_HTTP, "session"):
        _HTTP.session = requests.Session()
    deadline = monotonic() + 30
    with _HTTP.session.get(
        url,
        timeout=(4, 12),
        allow_redirects=False,
        stream=True,
        headers={"Referer": referer} if referer else {},
    ) as response:
        response.raise_for_status()
        if response.status_code != 200:
            raise _SourceError("来源未返回完整文件")
        raw = bytearray()
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            if len(raw) > 4_000_000:
                raise _SourceError("来源文件异常增大")
            if monotonic() > deadline:
                raise requests.Timeout()
        return bytes(raw), response.headers.get("Last-Modified")


def _reason(exc: Exception) -> str:
    if isinstance(exc, _SourceError):
        return str(exc)
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, requests.Timeout):
        return "请求超时"
    if isinstance(exc, requests.RequestException):
        return "网络不可用"
    return type(exc).__name__


def _status(exc: Exception) -> int | None:
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return exc.response.status_code
    return None


def _server_stamp(header: str | None) -> datetime | None:
    if header:
        try:
            stamp = parsedate_to_datetime(header)
            if stamp.tzinfo is not None:
                return stamp.astimezone(_CN)
        except (TypeError, ValueError, OverflowError):
            pass
    return None


def _row(series, code, day, value, source, url, available):
    return dict(
        series=series,
        code=code,
        date=day.isoformat(),
        value=float(value),
        source=source,
        url=url,
        available_at=available.astimezone(_CN).isoformat(timespec="seconds"),
    )


@lru_cache(maxsize=12)
def _calendar_month(year: int, month: int, today: date) -> tuple[date, ...]:
    calendar = json.loads(_get(_CAL + f"{year:04d}-{month:02d}")[0])["data"]
    per_day = {date.fromisoformat(r["jyrq"]): r["jybz"] for r in calendar}
    wanted = {date(year, month, i + 1) for i in range(monthrange(year, month)[1])}
    if (
        len(calendar) != len(per_day)
        or set(per_day) != wanted
        or not set(per_day.values()) <= {"0", "1"}
    ):
        raise _SourceError("日历月份、完整性或标志异常")
    return tuple(sorted(d for d, flag in per_day.items() if flag == "1"))


def _sessions(left: date, right: date, today: date) -> list[date]:
    """仅查最近所需月份，避免按自然日逐个猜测日报链接。"""
    days = []
    cursor = right
    while cursor >= left and len(days) < _MAX_REPORTS:
        with _LOCK:
            month = _read_with_retry(
                lambda day=cursor: _calendar_month(day.year, day.month, today), sleep
            )
        days.extend(d for d in reversed(month) if left <= d <= right)
        cursor = cursor.replace(day=1) - _DAY
    return sorted(days[:_MAX_REPORTS])


def _open(day: date) -> datetime:
    return datetime.combine(day, time(9, 30), _CN)


@lru_cache(maxsize=2)
def _us_regular_sessions(year: int) -> tuple[date, ...]:
    """Cboe 部分假日有全球时段观测，日终文件可能随下个常规交易日才发布。"""
    import exchange_calendars

    calendar = exchange_calendars.get_calendar(
        "XNYS",
        start=_VIX_LAUNCH.isoformat(),
        end=f"{year + 1}-01-31",
    )
    return tuple(d.date() for d in calendar.sessions)


def _vix(left, right, now, warnings):
    if left < _VIX_LAUNCH:
        warnings.append("现行 VIX 于2003-09-22发布，已排除此前的回算值。")
        left = _VIX_LAUNCH
    if left > right:
        return []
    raw, modified = _get(_VIX)
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if not {"DATE", "CLOSE"} <= set(reader.fieldnames or ()):
        raise _SourceError("VIX 字段缺失")
    ny = ZoneInfo("America/New_York")
    seen, invalid = {}, 0
    last = date.min
    for record in reader:
        try:
            day = datetime.strptime(record["DATE"], "%m/%d/%Y").date()
            last = max(day, last)
            if not left <= day <= right:
                continue
            close = float(record["CLOSE"])
            if not math.isfinite(close) or close <= 0 or day.weekday() >= 5:
                raise ValueError
        except (TypeError, ValueError):
            invalid += 1
            continue
        if day in seen:
            raise _SourceError("VIX 日期重复")
        seen[day] = close
    rows = []
    stamp = _server_stamp(modified)
    sessions = _us_regular_sessions(right.year)
    for day, close in seen.items():
        regular_day = sessions[bisect_left(sessions, day)]
        available = datetime.combine(regular_day, time(23), ny)
        # 整份文件的修改时间只约束最后一条，不能给历史行一律套上今天的时间。
        if day == last and stamp is not None:
            available = max(available, stamp)
        if available <= now:
            rows.append(_row("vix", "ALL", day, close, "cboe", _VIX, available))
    if invalid:
        warnings.append(f"Cboe VIX 有{invalid}行日期或收盘点数异常，已跳过。")
    if not seen and (right - left).days >= 7:
        warnings.append("Cboe VIX 请求范围内未返回收盘记录。")
    return rows


def _margin_period(left: date, right: date) -> dict[date, float]:
    params = dict(
        isPagination="true",
        tabType="",
        stockCode="",
        beginDate=left.strftime("%Y%m%d"),
        endDate=right.strftime("%Y%m%d"),
    )
    params.update(
        {
            "pageHelp.pageSize": 2000,
            "pageHelp.pageNo": 1,
            "pageHelp.beginPage": 1,
            "pageHelp.cacheSize": 1,
            "pageHelp.endPage": 1,
        }
    )
    response = json.loads(_get(_QUERY + "?" + urlencode(params), referer=_SSE)[0])
    records = response["result"]
    if (
        response.get("actionErrors")
        or response.get("fieldErrors")
        or not isinstance(records, list)
        or len(records) != int(response["pageHelp"]["total"])
    ):
        raise _SourceError("上交所返回错误或分页截断")
    values = {}
    for item in records:
        day = datetime.strptime(item["opDate"], "%Y%m%d").date()
        value = float(item["rzmre"])
        if (
            day in values
            or not left <= day <= right
            or item.get("stockCode")
            or not math.isfinite(value)
            or value < 0
            or day.weekday() >= 5
        ):
            raise _SourceError("融资记录不符合交易所汇总口径")
        values[day] = value
    return values


def _margin(left, right, now, warnings):
    cursor = max(date(2010, 3, 31), left)
    if cursor > right:
        return []
    # 上交所公开汇总页按日期区间查询。一次至多2000行，按六个自然年分段。
    _get(_SSE)
    # 仅多取足以确认区间末笔下一交易日的日期，绝不返回该日金额。
    limit = min(now.date(), right + timedelta(days=20))
    values = {}
    while cursor <= limit:
        last = min(limit, date(cursor.year + 5, 12, 31))
        try:
            block = _margin_period(cursor, last)
            if not block and (last - cursor).days > 20:
                warnings.append(f"上交所融资汇总 {cursor} 至 {last} 为空。")
            values.update(block)
        except Exception as exc:
            warnings.append(f"上交所融资汇总 {cursor} 至 {last} 未取得（{_reason(exc)}）。")
            if _status(exc) in _STOP_STATUSES:
                break
        cursor = last + _DAY
    days = sorted(values)
    rows = []
    for i, day in enumerate(days):
        if day > right or day >= now.date():
            break
        # 优先使用交易所下一条记录的日期。最新一期还未出现下一条时核实交易日历。
        if i + 1 < len(days):
            available = _open(days[i + 1])
        else:
            try:
                following = _sessions(day + _DAY, min(day + timedelta(days=20), now.date()), now.date())
                available = _open(following[0]) if following else now
            except Exception:
                available = now
                warnings.append(f"下一交易日未确认，{day} 沪市融资仅从本次核实时间起可用。")
        if available <= now:
            rows.append(_row("margin_buy", "ALL", day, values[day], "sse_margin", _SSE, available))
    return rows


def _parse_tables(day: date, first: str, table: str) -> tuple[dict, list[str]]:
    """先匹配日报日期和指数，再核对涨跌平合计、同份报告的两处换手率。"""
    header = re.sub(r"\s+", "", first)
    stamped = re.search(r"沪深300指数[（(](\d{4})年(\d{1,2})月(\d{1,2})日[)）]", header)
    if not stamped or date(*map(int, stamped.groups())) != day:
        raise _SourceError("指数日报日期不符")
    values, issues = {}, []
    counts = [
        re.search(key + r"(\d+)", header) for key in ("公司家数", "上涨家数", "下跌家数", "平盘家数")
    ]
    if all(counts):
        total, up, down, flat = (int(m.group(1)) for m in counts)
        if total == 300 and up + down + flat == total:
            values["breadth"] = 100 * up / total
    if "breadth" not in values:
        issues.append("涨跌平家数缺失或合计异常")
    for code, name in _INDICES.items():
        # 市场数据表每行固定七个百分数字段，最后一列才是日换手率。
        matches = [line for line in table.splitlines() if re.match(rf"^\s*{code}\s+{name}\s+", line)]
        if len(matches) != 1 or matches[0].count("%") != 7:
            continue
        field = re.search(r"\s(\d+(?:\.\d+)?)%\s*$", matches[0])
        if field and 0 <= float(field.group(1)) <= 100:
            values[code] = float(field.group(1))
    primary = re.search(r"日换手率(\d+(?:\.\d+)?)%", header)
    if not primary or float(primary.group(1)) != values.get("000300"):
        values.pop("000300", None)
    return values, issues


@lru_cache(maxsize=150)
def _daily_report(day: date, today: date) -> tuple[dict, datetime, list[str]]:
    """三个指数共享日报，每次只解析前三页，进程内仅缓存需要的数值。"""
    try:
        raw, modified = _get(_CSI.format(day))
    except requests.HTTPError as exc:
        # 同一份日报缺失时，三个指数在本日内共用一次查询结果。
        if _status(exc) == 404:
            return {}, _open(day + _DAY), ["HTTP 404"]
        raise
    if not raw.startswith(b"%PDF-"):
        raise _SourceError("日报未返回 PDF")
    doc = PdfReader(io.BytesIO(raw))
    try:
        first, second, third = [doc.pages[i].extract_text() for i in range(3)]
        result, issues = _parse_tables(day, first, second + "\n" + third)
    finally:
        doc.close()
    available = _open(day + _DAY)
    stamp = _server_stamp(modified)
    if stamp is not None:
        available = max(available, stamp)
    else:
        # 缺少可验证的服务器时间时只认本次成功读取。
        available = max(available, _now())
        issues.append("缺少修改时间，采用实测读取时间")
    return result, available, issues


def _reports(code: str, left: date, right: date, now: datetime, warnings: list[str]) -> list[dict]:
    right = min(right, now.date() - _DAY)
    if _open(right + _DAY) > now:
        right -= _DAY
    if left > right:
        return []
    # 首次更新只取最近64份。用户可指定更早的区间单独补充。
    days = _sessions(max(left, right - timedelta(days=125)), right, now.date())
    rows, missed = [], []
    deadline = monotonic() + 270
    failures = 0
    for day in reversed(days):
        if monotonic() >= deadline or failures >= 3:
            warnings.append("中证日报达到时间或连续失败上限，已保留成功日期。")
            break
        try:
            with _LOCK:
                values, available, issues = _daily_report(day, now.date())
            if not values:
                missed.append(f"{day} " + "、".join(issues or ["缺少匹配字段"]))
                failures += 1
                continue
            failures = 0
        except Exception as exc:
            missed.append(f"{day} {_reason(exc)}")
            failures += 1
            if _status(exc) in _STOP_STATUSES:
                break
            continue
        if available > _now():
            missed.append(f"{day} 尚未到可用时间")
            continue
        if code in values:
            rows.append(
                _row("turnover", code, day, values[code], "csi_daily", _CSI.format(day), available)
            )
        else:
            missed.append(f"{day} 换手率缺失或未通过校验")
        if code == "000300" and "breadth" in values:
            rows.append(
                _row("breadth", code, day, values["breadth"], "csi_daily", _CSI.format(day), available)
            )
        missed.extend(f"{day} {note}" for note in issues if code == "000300" or "时间" in note)
    if missed:
        warnings.append(f"中证日报 {code} 共{len(missed)}项需核对，含" + "、".join(missed[:3]))
    return rows


def fetch(code: str, start: str, end: str) -> dict:
    """按观测日筛选（含两端），返回已到可用时间的行。单源中断不清空其他来源。"""
    left, right = date.fromisoformat(start), date.fromisoformat(end)
    if left > right:
        raise ValueError("开始日期晚于结束日期")
    now = _now()
    right = min(right, now.date())
    rows, warnings = [], []
    if left > right:
        return {"rows": [], "warnings": ["请求区间尚未开始。"]}
    if code == "ALL":
        for label, reader in (("沪市融资", _margin), ("Cboe VIX", _vix)):
            try:
                rows.extend(reader(left, right, now, warnings))
            except Exception as exc:
                warnings.append(f"{label} 获取失败（{_reason(exc)}），保留已有数据。")
    elif code in _INDICES:
        try:
            rows = _reports(code, left, right, now, warnings)
        except Exception as exc:
            warnings.append(f"中证日报或交易日历获取失败（{_reason(exc)}），保留已有数据。")
    elif code == "000001":
        warnings.append("中证日报未列上证综指的换手率和涨跌家数。沪市股票汇总口径不同，未代填。")
    else:
        warnings.append(f"暂无 {code} 的同口径换手率或宽度来源。")
    return {"rows": sorted(rows, key=lambda r: (r["date"], r["series"])), "warnings": warnings}
