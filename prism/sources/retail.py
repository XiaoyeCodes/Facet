"""上证统计月报「股票账户新开户状况表」，仅供本地非商业研究。

统计沪市 A 股个人新开户数，不估算独立人数，不参与社交情绪评分。
每年只取一份年内累计月表，避免把不同版本的同月数据叠加。
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from time import monotonic

import requests

_HOME = "https://www.sse.com.cn/"
_REPORT = _HOME + "aboutus/publication/monthly/investor/"
_QUERY = "https://query.sse.com.cn/commonQuery.do"
_TABLE = "COMMON_SSE_TZZ_M_STOCK_ACCT_C"
_FIRST_YEAR = 2021
_CN = timezone(timedelta(hours=8))


class _ReportError(ValueError):
    """只把本地编写的错误提示传出。"""


def _now() -> datetime:
    return datetime.now(_CN).replace(microsecond=0)


def _accounts(value: object) -> int:
    # 表中单位为万户，精确到小数点后四位。逐位转换，避免浮点舍入。
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}\.[0-9]{4}", value):
        raise _ReportError("上交所个人开户数单位或精度异常")
    return int(value.replace(".", ""))


def _parse_report(data: dict, requested: str, current: str) -> dict[str, int]:
    """MDATE 为报表期次，TERM 为实际统计月份，current 为北京时间本月。"""
    if (
        not isinstance(data, dict)
        or data.get("sqlId") != _TABLE
        or data.get("actionErrors")
        or data.get("fieldErrors")
        or not isinstance(data.get("result"), list)
        or not data["result"]
        or not all(isinstance(row, dict) for row in data["result"])
    ):
        raise _ReportError("上交所开户月报缺失或表格类型异常")
    rows = data["result"]
    report = rows[0].get("MDATE")
    if (
        not isinstance(report, str)
        or not re.fullmatch(r"20[0-9]{2}(?:0[1-9]|1[0-2])", report)
        or int(report[:4]) < _FIRST_YEAR
        or report > current
        or (requested and report != requested)
        or any(row.get("MDATE") != report for row in rows)
    ):
        raise _ReportError("上交所开户月报期次异常")
    year = report[:4]
    by_term = {}
    for row in rows:
        term = row.get("TERM")
        if not isinstance(term, str) or term in by_term:
            raise _ReportError("上交所开户月份缺失或重复")
        by_term[term] = row

    total = by_term.get(year + "年合计", {})
    result = {}
    year_sum = 0
    for number in range(1, int(report[4:]) + 1):
        row = by_term.get(f"{year}.{number:02d}", {})
        count = _accounts(row.get("A_PERSON"))
        if count + _accounts(row.get("B_PERSON")) != _accounts(row.get("PERSON")):
            raise _ReportError("上交所个人开户分项与合计不符")
        year_sum += count
        # 尚未结束的月份、占位零、合计与累计总户数均不能充当观测。
        if count and f"{year}{number:02d}" < current:
            result[f"{year}-{number:02d}"] = count
    if year_sum != _accounts(total.get("A_PERSON")):
        raise _ReportError("上交所个人 A 股开户数与年度合计不符")
    return result


def _read(session: requests.Session, month: str, deadline: float) -> dict:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise _ReportError("上交所开户月报请求超时")
    with session.get(
        _QUERY,
        params={"sqlId": _TABLE, "isPagination": "false", "MDATE": month},
        headers={"Referer": _REPORT},
        timeout=(min(3, remaining), min(5, remaining)),
        allow_redirects=False,
        stream=True,
    ) as response:
        if response.status_code != 200:
            raise _ReportError("上交所开户月报暂不可用")
        raw = bytearray()
        for chunk in response.iter_content(8192):
            raw.extend(chunk)
            if len(raw) > 128 * 1024:
                raise _ReportError("上交所开户月报大小异常")
            if monotonic() > deadline:
                raise _ReportError("上交所开户月报请求超时")
        return json.loads(raw)


def fetch() -> dict:
    """读取最新一期和先前年度的 12 月报表，仅将本次实测时间记为可得时间。"""
    current = _now().strftime("%Y%m")
    deadline = monotonic() + 15
    try:
        with requests.Session() as session:
            latest = _read(session, "", deadline)
            values = _parse_report(latest, "", current)
            report_year = int(latest["result"][0]["MDATE"][:4])
            for year in range(report_year - 1, _FIRST_YEAR - 1, -1):
                month = f"{year}12"
                archive = _read(session, month, deadline)
                values.update(_parse_report(archive, month, current))
    except _ReportError:
        raise
    except requests.Timeout:
        raise _ReportError("上交所开户月报请求超时") from None
    except requests.RequestException:
        raise _ReportError("上交所开户月报网络不可用") from None
    except (ValueError, RecursionError):
        raise _ReportError("上交所开户月报格式异常") from None
    if not values:
        raise _ReportError("上交所开户月报暂无已结束月份的有效数据")
    return {
        "source": "sse_retail",
        "url": _HOME,
        "asof": max(values),
        "seen": _now().isoformat(),
        "items": [
            {"month": month, "accounts": count}
            for month, count in sorted(values.items())
        ],
    }
