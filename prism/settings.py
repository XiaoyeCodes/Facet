"""本地研究配置。无外部配置写入权限，也不接受客户端控制文件路径。"""

import json
import math
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BJT = timezone(timedelta(hours=8))
HOME = Path(os.getenv("PRISM_HOME", str(ROOT / ".runtime"))).expanduser()
DEFAULT = ROOT / "config" / "defaults.json"


def now():
    return datetime.now(BJT).replace(microsecond=0)


def instant(value):
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("需要带时区的日期和时间")
    return moment.astimezone(BJT).replace(microsecond=0).isoformat()


def _merge(dst, patch):
    if not isinstance(patch, dict) or not patch.keys() <= dst.keys():
        raise ValueError("本机配置包含未知字段或数据类型不正确")
    for key, value in patch.items():
        if isinstance(dst[key], dict):
            _merge(dst[key], value)
        elif type(value) is type(dst[key]) or (
            type(dst[key]) in (float, int) and type(value) in (int, float)
        ):
            dst[key] = value
        else:
            raise ValueError("配置项类型不符，请对照默认文件")


def settings():
    cfg = json.loads(DEFAULT.read_text(encoding="utf-8-sig"))
    override = HOME / "settings.json"
    if override.is_file():
        custom = json.loads(override.read_text(encoding="utf-8-sig"))
        if not isinstance(custom, dict) or not set(custom) <= set(cfg) - {"indices"}:
            raise ValueError("本机配置出现未知字段或尝试改写指数清单")
        _merge(cfg, custom)
    if cfg["benchmark"] not in cfg["indices"]:
        raise ValueError("benchmark 不在指数清单中")
    if date.fromisoformat(cfg["start"]).isoformat() != cfg["start"]:
        raise ValueError("start 需用 YYYY-MM-DD")
    datetime.strptime(cfg["daily_time"], "%H:%M")
    if any(
        type(cfg[k]) != int
        for k in (
            "rank_days",
            "rank_min",
            "valuation_min",
            "valuation_days",
            "trend_days",
            "vol_days",
            "alert_level",
            "min_events",
        )
    ):
        raise ValueError("天数、事件数和提醒分数需为整数")
    if not (
        0.4 <= cfg["split"] <= 0.9
        and 0.05 <= cfg["drawdown"] < 1
        and 55 <= cfg["alert_level"] <= 95
        and cfg["min_events"] >= 2
    ):
        raise ValueError("检查时间切分、回撤阈值、预警及最低事件数")
    if not (
        2 <= cfg["vol_days"] <= 1000
        and 2 <= cfg["trend_days"] <= 1000
        and 5 <= cfg["rank_min"] <= cfg["rank_days"] <= 5000
        and 5 <= cfg["valuation_min"] <= cfg["valuation_days"] <= 10000
    ):
        raise ValueError("检查排名、动量和估值窗口")
    if not isinstance(cfg["update_enabled"], bool):
        raise ValueError("update_enabled 必须是布尔值")
    social = cfg["social"]
    if (
        any(type(social[k]) != int for k in ("window", "min_days", "min_posts", "min_platforms"))
        or not 1 <= social["min_days"] <= social["window"] <= 5000
        or social["min_posts"] <= 0
        or not 2 <= social["min_platforms"] <= 3
    ):
        raise ValueError("请检查社交样本窗口、最低日数、主帖数和跨平台数量")
    if not all(
        re.fullmatch(r"csindex|import_[A-Za-z0-9_]{1,28}", key)
        for key in cfg["valuation_sources"].values()
    ):
        raise ValueError("估值来源仅支持 csindex 或授权导入编码")
    for weights, required in [
        (cfg["fear_weights"], {"momentum", "volatility", "activity", "breadth", "margin"}),
        (cfg["temperature_weights"], {"fear", "broad"}),
        (cfg["social"]["weights"], {"xhs", "weibo", "douyin"}),
    ]:
        if set(weights) != required or not all(
            math.isfinite(w) and 0 < w <= 100 for w in weights.values()
        ):
            raise ValueError("权重项必须完整且为正数")
    return cfg
