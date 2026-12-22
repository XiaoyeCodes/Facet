"""中债国债到期收益率曲线的 10 年期日值，单位为百分数。"""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from time import sleep

import requests
from bs4 import BeautifulSoup

from ..settings import BJT, now

_BASE = "https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/"
_HISTORY = _BASE + "showHistory?locale=cn_ZH"
_CURVE = "中债国债收益率曲线"
_FIRST = date(2006, 3, 1)
_RELEASE = time(17, 30)

SOURCES = [
    dict(
        id="chinabond",
        name="中央结算公司 · 中债国债收益率曲线",
        url=_HISTORY,
        fields="10 年期人民币国债到期收益率（%）",
        frequency="债市工作日，北京时间 17:30 发布",
        access="官网公开查询，仅供个人本地研究。未经许可请勿转载或开发演绎产品。",
        notes="2006-03-01 起，按公布时刻估计可得时间。保留债市工作日，缺值不填补。"
        "与指数估值配对时需同时满足日期及可得时间要求。",
    ),
]


def _parse(html: bytes, first: date, last: date) -> list[dict]:
    page = BeautifulSoup(html, "lxml", from_encoding="utf-8")
    lines = page.select("#gjqxData table tr")
    if not lines:
        raise ValueError("未找到中债历史表")
    # 收益率列保留了空白期限，表头还夹有 HTML 注释，按文字定位而非按序号。
    header = [cell.get_text(strip=True) for cell in lines[0].find_all(["td", "th"])]
    labels = ("曲线名称", "日期", "10年")
    if any(header.count(label) != 1 for label in labels):
        raise ValueError("中债历史表表头不符")
    curve_col, date_col, value_col = map(header.index, labels)
    values: dict[date, float] = {}
    for tr in lines[1:]:
        cells = [cell.get_text(strip=True) for cell in tr.find_all("td")]
        if len(cells) != len(header) or cells[curve_col] != _CURVE:
            raise ValueError("中债历史表行或曲线名称不符")
        day = date.fromisoformat(cells[date_col])
        value = float(cells[value_col])
        if not first <= day <= last or not math.isfinite(value):
            raise ValueError("中债历史表日期或收益率异常")
        if day in values and values[day] != value:
            raise ValueError("中债历史表同日收益率冲突")
        values[day] = value
    return [
        dict(
            series="bond10",
            code="ALL",
            date=day.isoformat(),
            value=values[day],
            source="chinabond",
            url=_HISTORY,
            available_at=datetime.combine(day, _RELEASE, BJT).isoformat(),
        )
        for day in sorted(values)
    ]


def fetch(code: str, start: str, end: str) -> dict:
    """按自然年倒序查询闭区间，最终按日期升序返回。官网单次最多查询一年。"""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if code != "ALL":
        raise ValueError("中债国债收益率为全市场序列，请使用 ALL")
    if first > last or first.isoformat() != start or last.isoformat() != end:
        raise ValueError("请使用 YYYY-MM-DD 日期，起日不得晚于结束日")
    stamp = now()
    first = max(first, _FIRST)
    last = min(last, stamp.date() - timedelta(days=int(stamp.time() < _RELEASE)))
    rows, warnings = [], []
    with requests.Session() as session:
        while first <= last:
            left = max(first, date(last.year, 1, 1))
            params = dict(
                startDate=left.isoformat(),
                endDate=last.isoformat(),
                gjqx="10",
                qxId="hzsylqx",
                locale="cn_ZH",
            )
            try:
                response = session.get(
                    _BASE + "historyQuery", params=params, timeout=(5, 15), allow_redirects=False
                )
                if response.status_code != 200:
                    warnings.append(
                        f"中债查询返回 HTTP {response.status_code}，"
                        f"{first} 至 {last} 暂停更新，保留已有数据。"
                    )
                    break
                batch = _parse(response.content, left, last)
                rows.extend(batch)
                # 长窗口被截断时，正常的 HTTP 状态和表头不足以证明整段都已返回。
                days = [
                    left - timedelta(days=1),
                    *(date.fromisoformat(r["date"]) for r in batch),
                    last + timedelta(days=1),
                ]
                if any((b - a).days > 15 for a, b in zip(days, days[1:])):
                    warnings.append(f"中债 {left} 至 {last} 内有连续 15 天或更久无数据，请核对官网。")
            except (requests.RequestException, ValueError) as exc:
                warnings.append(
                    f"中债 {first} 至 {last} 暂停更新（{type(exc).__name__}），保留已有记录。"
                )
                break
            last = left - timedelta(days=1)
            if first <= last:
                sleep(0.6)
    rows.sort(key=lambda row: row["date"])
    return {"rows": rows, "warnings": warnings}
