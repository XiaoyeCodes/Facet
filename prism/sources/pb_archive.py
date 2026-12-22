"""沪深300历史月报正文的 PB。只用于事后描述，与行情及回测输入隔离。"""

from __future__ import annotations

import io
import math
import re
import sqlite3
from datetime import date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from time import monotonic, sleep

import requests
from pypdf import PdfReader

from ..settings import BJT, HOME, now
from .valuation import _sessions

_HOME = "https://www.csindex.com.cn/"
_REPORTS = _HOME + "csindex-home/research/queryResearchByVo"
_PRICES = _HOME + "csindex-home/perf/index-perf"
_PDF = "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/researches/files/zh_CN/"
_FIRST, _LAST = date(2015, 1, 1), date(2023, 9, 30)
_LIMIT = 12
_TITLE = re.compile(r"中证指数(\d{4})年(\d{1,2})月份?运行(?:报告|月报)")
SOURCES = [
    dict(
        id="pb_archive",
        name="中证指数 · 沪深300历史月报",
        url=_HOME,
        fields="月末市净率（倍），限沪深300，独立历史对照",
        frequency="按月，2015年1月至2023年9月的运行报告",
        access="官网公开 PDF，仅供本地非商业研究，未经许可不得转载",
        notes="取月报正文中的月末市净率。2018年11月前后可比性待核，早期部分附表与正文不同。"
        "历史成分、权重和负净资产处理未核实。仅供事后描述，不拼接快照或参与评分。",
    )
]


def _stored() -> set[str]:
    """只读已入库日期，避免刷新时重复下载历史报告。"""
    path = HOME / "prism.sqlite"
    if not path.is_file():
        return set()
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    try:
        return {
            row[0]
            for row in db.execute(
                "SELECT DISTINCT day FROM obs WHERE series='pb_archive' AND code='000300' "
                "AND source='pb_archive'"
            )
        }
    finally:
        db.close()


def _request(client, url: str, **kwargs):
    method = "POST" if "json" in kwargs else "GET"
    response = client.request(method, url, allow_redirects=False, timeout=(4, 12), **kwargs)
    if response.status_code != 200:
        raise ValueError("公开数据请求失败")
    return response


def _json(response) -> dict:
    body = response.json()
    if (
        not isinstance(body, dict)
        or str(body.get("code")) != "200"
        or body.get("success") is False
        or not isinstance(body.get("data"), list)
    ):
        raise ValueError("中证数据格式异常")
    return body


def _catalogue(client) -> dict[tuple[int, int], dict]:
    result = {}
    for page in range(1, 5):
        query = dict(
            pager=dict(pageNum=page, pageSize=40),
            filter=dict(
                updateFreq=["monthly"],
                reportSubclass=[],
                report=[],
                analysis=["index_running"],
                theme=[],
                publishDateRange=[],
                lang="cn",
            ),
        )
        payload = _json(_request(client, _REPORTS, json=query))
        for item in payload["data"]:
            match = _TITLE.fullmatch(item["fileName"])
            if not match:
                continue
            month = (int(match[1]), int(match[2]))
            if month in result:
                raise ValueError("同一月份报告不唯一")
            result[month] = item
        if page * 40 >= int(payload["total"]):
            break
    return result


def _closes(client, days: list[date]) -> dict[date, float]:
    # 查询首日为已核验的交易日，避免把数据源生成的起日补值当作真实记录。
    expected = {day.strftime("%Y%m%d"): day for day in days}
    params = dict(indexCode="000300", startDate=min(expected), endDate=max(expected))
    items = _json(_request(client, _PRICES, params=params))["data"]
    result = {}
    for item in items:
        day = expected.get(str(item["tradeDate"]))
        if not day or item["indexCode"] != "000300":
            continue
        close = float(item["close"])
        if (
            math.isfinite(close)
            and close > 0
            and float(item["tradingVol"]) > 0
            and float(item["tradingValue"]) > 0
        ):
            if day in result and result[day] != close:
                raise ValueError("月末收盘价冲突")
            result[day] = close
    return result


def _parse(text: str, day: date, close: float) -> float:
    """限定指数分析正文和自然月，不用附表、行业数值或上期比较值补缺。"""
    # 跨页时页码会与下页首行的月份连在一起，先识别并剔除整行页眉。
    text = re.sub(r"定期分析报告\s*(?:内部资料\s*仅供交流\s*\d+|\d+\s*/\s*\d+)[ \t]*\n", "", text)
    compact = re.sub(r"\s+", "", text)
    heading = re.search(r"沪深300指数(?:运行)?分析", compact)
    if not heading:
        raise ValueError("缺少指数分析标题")
    block = compact[heading.end() :].split("行业市盈率", 1)[0]
    quotes = re.findall(
        rf"(?<!\d){day.month}月末沪深300指数滚动市盈率[^。，,；]{{0,10}}?"
        r"\d+(?:\.\d+)?倍[，,]市净率(?:为)?(\d+(?:\.\d+)?)倍",
        block,
    )
    if len(quotes) != 1 or not 0 < float(quotes[0]) < 100:
        raise ValueError("月末 PB 缺失或冲突")
    # 正文有时写作“从上月末…上涨至…点”，有时写作“月末收盘…点”。
    points = re.findall(
        r"(?:月末收[于盘](?:于)?|最终报收于|从上月末\d+(?:\.\d+)?点(?:上涨|下跌|攀升)至)"
        r"(\d+(?:\.\d+)?)(?:点|，高点)",
        block[:230],
    )
    # 报告与日行情均列两位小数，允许相差一个末位单位。
    if len(points) != 1 or not math.isclose(float(points[0]), close, rel_tol=0, abs_tol=0.010001):
        raise ValueError("月末点位未通过核对")
    return float(quotes[0])


def _column_layout(reader, day: date, close: float) -> float:
    """2017年两份分栏文件存在叠字。只从正文读 PB，表1只核收盘。"""
    text = re.sub(r"\s+", "", reader.pages[4].extract_text(extraction_mode="layout"))
    quotes = re.findall(
        rf"(?<!\d){day.month}月月末沪深300指数滚动动市盈率为为\d+\.\d+倍，市净率为(\d+\.\d{{2}})倍",
        text,
    )
    table = reader.pages[9].extract_text()
    points = re.findall(r"^沪深300\s+(\d+\.\d+)\s+", table, re.M)
    if (
        len(quotes) != 1
        or not 0 < float(quotes[0]) < 100
        or "成份指数市场数据" not in table
        or len(points) != 1
        or float(points[0]) != close
    ):
        raise ValueError("分栏版报告未通过校验")
    return float(quotes[0])


def _read_report(client, meta: dict, day: date, close: float, observed: datetime) -> dict:
    title = _TITLE.fullmatch(meta["fileName"])
    name = meta["reportFileName"]
    listed = date.fromisoformat(meta["fileDate"])
    if (
        not title
        or (int(title[1]), int(title[2])) != (day.year, day.month)
        or meta["fileType"] != "pdf"
        or meta["filePath"] != _PDF + name
        or not re.fullmatch(r"[\w（）() \-]+\.pdf", name)
        or listed <= day
        or listed > observed.date()
    ):
        raise ValueError("报告地址或日期异常")
    response = _request(client, meta["filePath"])
    if not response.content.startswith(b"%PDF-") or len(response.content) > 8_000_000:
        raise ValueError("报告格式或大小异常")
    reader = PdfReader(io.BytesIO(response.content))
    if day.year == 2017 and day.month in (2, 5):
        pb = _column_layout(reader, day, close)
    else:
        text = "\n".join(p.extract_text() for p in reader.pages[2:8])
        pb = _parse(text, day, close)
    # 目录有时只给出次月首日，早于 PDF 制作时间。以最晚可核验时刻为准。
    modified = response.headers.get("Last-Modified")
    stamp = parsedate_to_datetime(modified) if modified else observed
    if stamp.tzinfo is None:
        raise ValueError("报告时间缺少时区")
    times = [datetime.combine(listed + timedelta(days=1), time(), tzinfo=BJT), stamp.astimezone(BJT)]
    if reader.metadata:
        for t in (reader.metadata.creation_date, reader.metadata.modification_date):
            if t:
                times.append(t.astimezone(BJT) if t.tzinfo else t.replace(tzinfo=BJT))
    available = max(times).replace(microsecond=0)
    if available > observed:
        raise ValueError("报告尚未发布")
    return dict(
        series="pb_archive",
        code="000300",
        date=day.isoformat(),
        value=pb,
        source="pb_archive",
        url=_HOME,
        available_at=available.isoformat(),
    )


def fetch(code: str, start: str, end: str) -> dict:
    """只返回闭区间内尚未入库的月末样本。每次限量、串行补齐。"""
    if code != "000300":
        return {"rows": [], "warnings": ["历史月报仅覆盖沪深300。"]}
    left, right = date.fromisoformat(start), date.fromisoformat(end)
    if left.isoformat() != start or right.isoformat() != end or left > right:
        raise ValueError("请使用 YYYY-MM-DD 日期，起日不得晚于结束日")
    result = {"rows": [], "warnings": []}
    if left > _LAST or right < _FIRST:
        return result
    warnings = result["warnings"]
    observed = now()
    # 先按完整自然月确定最后一个交易日，再按查询范围筛选，防止把月中误作月末。
    month_ends = {(d.year, d.month): d for d in _sessions() if _FIRST <= d <= _LAST}
    try:
        stored = _stored()
        missing = [
            d
            for d in month_ends.values()
            if left <= d <= right and d < observed.date() and d.isoformat() not in stored
        ]
        if not missing:
            return result
        with requests.Session() as client:
            reports = _catalogue(client)
            days = missing[:_LIMIT]
            closes = _closes(client, days)
            failed = []
            deadline = monotonic() + 45
            count = 0
            for day in days:
                if monotonic() > deadline:
                    break
                if count:
                    sleep(0.4)
                count += 1
                try:
                    item = reports[(day.year, day.month)]
                    result["rows"].append(_read_report(client, item, day, closes[day], observed))
                except Exception:
                    # 某一期文档缺失、格式变化或解析失败时仍保留已核验的其它月份。
                    failed.append(day.strftime("%Y-%m"))
            if failed:
                warnings.append("月末 PB 未通过文件、日期或收盘校验：" + "、".join(failed))
            if len(missing) > count:
                warnings.append(f"月报分批读取，余下 {len(missing) - count} 期待下次更新。")
    except (requests.RequestException, sqlite3.Error, ValueError, KeyError, TypeError, OSError) as exc:
        warnings.append(f"历史月报读取失败（{type(exc).__name__}），保留已存记录。")
    return result
