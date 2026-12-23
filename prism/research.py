"""Projection of a single benchmark as of a specific local timestamp."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from functools import cached_property
from threading import RLock

import numpy as np
import pandas as pd

from . import bottom, frenzy, frenzy_validation
from .factors import (
    PLATFORMS,
    SIGNALS,
    UNITS,
    WEIGHTS,
    add_factors,
    align,
    compose,
    crash_events,
    finite,
    neighbors,
    opinion_days,
)
from .sentiment import aggregate
from .settings import now
from .sources.valuation import _sessions
from .validation import evaluate, independent

MODEL_VERSION = "prism-1.0"
_FACTORS = (
    "valuation_sources",
    "start",
    "trend_days",
    "vol_days",
    "rank_days",
    "rank_min",
    "valuation_days",
    "valuation_min",
    "fear_weights",
    "temperature_weights",
    "social",
)


def _row(frame, i=-1):
    if len(frame) < abs(i) or frame.empty:
        return {}
    return {
        "date": frame.index[i].date().isoformat(),
        **{k: finite(v, 6) for k, v in frame.iloc[i].items()},
    }


def _points(x):
    return [finite(v, 6) for v in x]


def _metric(observations, cfg, k, days):
    """Latest displayed raw release and its own (non-predictive) trailing distribution."""
    if not observations:
        return {"unit": UNITS[k], "count": 0, "value": None, "rank": None}
    dates = sorted(observations)
    point = observations[dates[-1]]
    v = point["value"]
    out = {"unit": UNITS[k], "count": len(dates), "start": dates[0], "rank": None, **point}
    if k not in ("pe", "pb", "yield_gap", "vix", "turnover", "breadth", "margin_buy"):
        return out
    length, min_n = (
        (cfg["valuation_days"], cfg["valuation_min"])
        if k in ("pe", "pb", "yield_gap")
        else (cfg["rank_days"], cfg["rank_min"])
    )
    hist = sorted(d for d in dates if d < dates[-1])
    if k in ("pe", "pb", "yield_gap"):
        previous_days = [d for d in days if d < dates[-1]]
        if len(previous_days) >= length:
            hist = [d for d in hist if d >= previous_days[-length]]
    hist = hist[-length:]
    past = np.array([observations[d]["value"] for d in hist])
    less, equal = int((past < v).sum()), int((past == v).sum())
    out.update(
        window=length,
        minimum=min_n,
        n=len(hist),
        less=less,
        equal=equal,
        rank=finite((less + equal / 2) * 100 / len(hist)) if len(hist) >= min_n else None,
        from_date=hist[0] if hist else None,
        to_date=hist[-1] if hist else None,
    )
    return out


def _opinion_summary(items, days):
    v = [r for r in items if r["eligible"] and r["verified"] and r["direction"] is not None]
    signs = [int(np.sign(r["direction"])) for r in v]
    flips = sum(a != b for a, b in zip(signs, signs[1:]))
    return {
        "records": len(items),
        "verified": sum(bool(r["verified"]) for r in items),
        "eligible": len(v),
        "changes": flips,
        "frequency": finite(100 * flips / (len(v) - 1)) if len(v) > 1 else None,
        "intensity": finite(sum(abs(r["direction"]) for r in v) / len(v)) if v else None,
        "scope": dict(Counter(r["scope"] for r in items if r["verified"])),
        "last": v[0]["published_at"] if v else None,
        "direction": opinion_days(v, days, "live").get(days[-1]) if days else None,
        "review": opinion_days(v, days, "review").get(days[-1]) if days else None,
    }


class Book:
    def __init__(self, store, code, cfg, cutoff):
        self.code, self.name = code, cfg["indices"][code]
        self.cfg, self.cutoff = cfg, cutoff
        today = date.fromisoformat(cutoff[:10])
        rows = store.observations(code, cutoff)
        rows = [
            r
            for r in rows
            if r["series"] not in ("pe", "pb") or r["source"] == cfg["valuation_sources"][r["series"]]
        ]
        calendar = [s.isoformat() for s in _sessions() if cfg["start"] <= s.isoformat() <= cutoff[:10]]
        self.base, self.prov, self.pub = align(rows, cutoff, cfg["start"], set(calendar))
        days = (
            self.base.close.dropna().index.strftime("%Y-%m-%d").tolist() if not self.base.empty else []
        )
        self.days = days
        self.asof = days[-1] if days else None
        self.calendar_end = _sessions()[-1].isoformat()
        self.missing_days = (
            self.base.index[self.base.close.isna()].strftime("%Y-%m-%d").tolist() if days else []
        )
        self.lag = sum(
            1
            for d in _sessions()
            if days
            and days[-1] < d.isoformat()
            and d <= today
            and (d < today or cutoff[11:16] >= "20:35")
        )
        # Missing prices never move speeches or discussions to a later session.
        # A current incomplete session (or weekend batch) is for display only.
        dates = calendar + ([cutoff[:10]] if not calendar or calendar[-1] < cutoff[:10] else [])
        items = store.opinions(cutoff)
        self.opinions = items
        self.opinion_summary = _opinion_summary(items, dates)
        posts = store.posts(cutoff)
        self.social = aggregate(posts, dates, **cfg["social"])
        self.retail = frenzy.calculate(store, calendar, cutoff) if days else pd.DataFrame()
        if days:
            self.full = compose(add_factors(self.base, cfg), self.social, items, cfg, calendar)
            self.full = self.full.join(self.retail)
            self.frame = self.full.dropna(subset=["close"])
        else:
            self.frame = pd.DataFrame(
                columns=["close", *SIGNALS], index=pd.DatetimeIndex([]), dtype=float
            )
        self.raw = {k: _metric(self.pub.get(k, {}), cfg, k, calendar) for k in UNITS}
        self.latest, self.previous = _row(self.frame), _row(self.frame, -2)
        self.summary = {
            p: next((r for r in reversed(self.social) if r["platform"] == p), None) for p in PLATFORMS
        }
        self.events = (
            crash_events(self.frame, self.pub, cfg["drawdown"])
            if days and not self.missing_days
            else []
        )
        self.analogs = neighbors(self.frame) if days and not self.missing_days else []
        self.archive = {r["day"]: r for r in rows if r["series"] == "pb_archive"}
        ad = sorted(self.archive)
        for event in self.events:
            for key in ("pre", "peak", "trigger", "low", "recovery"):
                if pt := event[key]:
                    # Previous or same month-end, with its actual date. Retrospective only.
                    day = next((day for day in reversed(ad) if day <= pt["date"]), None)
                    if day and (date.fromisoformat(pt["date"]) - date.fromisoformat(day)).days <= 35:
                        pt.update(pb_archive=self.archive[day]["value"], archive_date=day)
        self.archive_meta = {}
        if self.archive:
            self.archive_meta = {
                "start": ad[0],
                "end": ad[-1],
                "count": len(ad),
                "items": [self.archive[day] for day in ad],
                "source": self.archive[ad[-1]]["source"],
                "url": self.archive[ad[-1]]["url"],
            }
        self.counts = {k: int(self.frame[k].count()) for k in SIGNALS}
        self.alerts = self._alerts()
        self.components = self._components()
        self.store = store

    def _components(self):
        if not self.days:
            return []
        weights = self.cfg["fear_weights"]
        total = sum(weights.values())
        r = self.latest
        prev = self.previous
        parts = []
        for k in WEIGHTS:
            score = k + "_score"
            pts = k + "_contribution"
            target = weights[k] / total
            actual = (
                target / r["fear_coverage"] if r.get(score) != None and r.get("fear") != None else 0
            )
            delta = (
                (r.get(pts) or 0) - (prev.get(pts) or 0)
                if r.get("fear") is not None and prev.get("fear") is not None
                else None
            )
            parts.append(
                {
                    "name": SIGNALS[score],
                    "id": k,
                    "score": r.get(score),
                    "weight": finite(actual, 6),
                    "nominal": finite(target, 6),
                    "points": r.get(pts),
                    "delta": finite(delta),
                }
            )
        return parts

    def _alerts(self):
        alerts = []

        def add(t, s, tag, page):
            alerts.append(dict(title=t, detail=s, severity=tag, page=page))

        if not self.days:
            add("等待基准行情", "首次获取完成后才会发布相关信号。", "warn", "sources")
            return alerts
        if self.missing_days:
            add(
                "交易日有缺口",
                f"缺少 {len(self.missing_days)} 个收盘，已暂停历史检验。",
                "warn",
                "sources",
            )
        if self.cutoff[:10] > self.calendar_end:
            add("本地交易日历到期", "请更新 exchange-calendars 或经核验的交易日历。", "warn", "sources")
        if self.lag:
            add("行情更新滞后", f"已落后 {self.lag} 个已完成的交易日，请检查来源。", "warn", "sources")
        threshold = self.cfg["alert_level"]
        for k, page in (
            ("temperature", "overview"),
            ("fear", "fear"),
            ("frenzy", "frenzy"),
            ("broad", "social"),
            ("xhs", "social"),
            ("pe_rank", "valuation"),
            ("vix_rank", "fear"),
            ("xhs_volume", "social"),
            ("xhs_jump", "social"),
            ("xhs_authors", "social"),
            ("allin", "social"),
        ):
            v = self.latest.get(k)
            prev = self.previous.get(k)
            if v is not None and (v >= threshold or v <= 100 - threshold):
                add(
                    SIGNALS[k] + ("处于高位" if v >= threshold else "处于低位"),
                    f"{self.asof} 收录 {v:.1f} 分，观察阈值为 {100 - threshold:g} / {threshold:g}。",
                    "watch",
                    page,
                )
            if v is not None and prev is not None and abs(v - prev) >= 20:
                add(SIGNALS[k] + "单日变化明显", f"较上一交易日 {v - prev:+.1f} 点。", "watch", page)
        if self.latest.get("temperature") is None:
            add(
                "综合温度暂停发布",
                "交易情绪和多平台样本必须同日达标。缺失部分不补零。",
                "info",
                "social",
            )
        if self.raw["pb"]["rank"] is None:
            add(
                "PB 历史样本不足",
                f"当前来源有 {self.raw['pb']['count']} 条，分位须至少有 {self.cfg['valuation_min']} 条先前观测。",
                "info",
                "valuation",
            )
        if self.latest.get("fear_coverage") != self.previous.get("fear_coverage"):
            add(
                "交易情绪覆盖变化",
                "本期参与计分的权重发生变化，对比时请查看固定三项对照。",
                "info",
                "fear",
            )
        return alerts

    def compact(self):
        return {
            "code": self.code,
            "name": self.name,
            "asof": self.asof,
            "n": len(self.frame),
            "latest": self.latest,
            "previous": self.previous,
            "metrics": self.raw,
            "lag": self.lag,
            "alerts": self.alerts,
            "spark": _points(self.frame.close.tail(50)),
        }

    @cached_property
    def bottom_report(self):
        return bottom.report(self.full if self.days else self.frame)

    @cached_property
    def frenzy_report(self):
        if not self.days:
            return None
        return {
            "detail": frenzy.detail(self.retail, self.asof),
            "summary": frenzy_validation.summary(self.full),
        }

    def dashboard(self):
        return dict(
            self.compact(),
            cutoff=self.cutoff,
            start=self.days[0] if self.days else None,
            social=self.summary,
            frenzy=self.frenzy_report,
            components=self.components,
            counts=self.counts,
            opinion_summary=self.opinion_summary,
            crashes=self.events,
            analogs=self.analogs,
            archive=self.archive_meta,
            gaps=self.missing_days[:12],
            calendar_end=self.calendar_end,
            aligned=self.trace(self.asof) if self.days else {},
            reports=self.social[-500:],
        )

    def trace(self, day):
        if day not in self.days:
            raise ValueError("选择有效交易日")
        i = self.days.index(day)
        point = _row(self.frame, i)
        point["frenzy_detail"] = frenzy.detail(self.retail, day)
        i = self.full.index.get_loc(pd.Timestamp(day))
        point["inputs"] = {k: byday.get(day) for k, byday in self.prov.items()}
        point["social"] = [r for r in self.social if r["date"] == day]
        point["ranks"] = {}
        for key in (
            "pe",
            "pb",
            "yield_gap",
            "momentum",
            "volatility",
            "relative_volume",
            "turnover",
            "margin",
            "breadth",
            "vix",
        ):
            window = (
                self.cfg["valuation_days"]
                if key in ("pe", "pb", "yield_gap")
                else self.cfg["rank_days"]
            )
            h = self.full[key].iloc[max(0, i - window) : i].dropna()
            v = self.full[key].iat[i]
            point["ranks"][key] = {
                "n": len(h),
                "value": finite(v, 8),
                "less": int((h < v).sum()) if np.isfinite(v) else None,
                "equal": int((h == v).sum()) if np.isfinite(v) else None,
                "start": h.index[0].date().isoformat() if len(h) else None,
            }
        return point

    def history(self, length=252, fields=None):
        available = self.full if self.days else self.frame
        f = available.tail(length) if length else available
        result = {"date": f.index.strftime("%Y-%m-%d").tolist()}
        for k in fields or f.columns:
            if k in f:
                result[k] = _points(f[k])
        return result

    def _guard(self):
        if self.missing_days:
            raise ValueError("行情有交易日缺口。请先全量刷新以修复。")
        if len(self.frame) < 3:
            raise ValueError("至少需要三个已收盘的交易日")

    def cohort(self, vintage):
        """For actual records never assign an old signal to a catch-up fetch."""
        if vintage == "history":
            return self.frame
        if vintage != "recorded":
            raise ValueError("请选择历史重建或本机留痕")
        selected = {}
        for r in self.store.query(
            """SELECT asof,stamp,data FROM snapshots WHERE code=?
               AND substr(stamp,1,10)=asof AND stamp<=? ORDER BY stamp""",
            (self.code, self.cutoff),
        ):
            doc = json.loads(r["data"])
            if doc.get("version") != MODEL_VERSION or r["asof"] not in self.days:
                continue
            if any(doc["parameters"].get(k) != self.cfg[k] for k in _FACTORS):
                continue
            selected[r["asof"]] = {
                k: v for k, v in doc["latest"].items() if k in SIGNALS and k != "review"
            }
        base = self.frame[["close"]].copy()
        if selected:
            base = base.loc[min(selected) :]
        else:
            base = base.iloc[0:0]
        data = pd.DataFrame.from_dict(selected, orient="index", columns=list(SIGNALS), dtype=float)
        data.index = pd.to_datetime(data.index)
        return base.join(data)

    def recorded_trace(self, day):
        if day not in self.days:
            raise ValueError("选择有效交易日")
        for r in self.store.query(
            """SELECT stamp,data FROM snapshots WHERE code=? AND asof=?
               AND substr(stamp,1,10)=asof AND stamp<=? ORDER BY stamp DESC""",
            (self.code, day, self.cutoff),
        ):
            doc = json.loads(r["data"])
            if (
                doc.get("version") == MODEL_VERSION
                and "trace" in doc
                and all(doc["parameters"].get(k) == self.cfg[k] for k in _FACTORS)
            ):
                return dict(doc["trace"], recorded_at=r["stamp"])
        raise ValueError("当日没有同模型和同参数的留痕快照")

    def test(self, signal, threshold=None, split=None, horizons=(5, 20, 60), vintage="history"):
        self._guard()
        if signal not in SIGNALS:
            raise ValueError("未知信号")
        cohort = self.cohort(vintage)
        if signal == "frenzy" and (start := cohort[signal].first_valid_index()) is not None:
            cohort = cohort.loc[start:]
        out = evaluate(
            cohort,
            signal,
            threshold=threshold or self.cfg["alert_level"],
            split=split or self.cfg["split"],
            horizons=horizons,
            min_events=self.cfg["min_events"],
        )
        out.update(vintage=vintage, start=cohort.index[0].date().isoformat() if len(cohort) else None)
        if vintage == "recorded":
            out["warnings"].insert(
                0,
                "仅取交易日当日、同模型和同参数最后一次快照。跨日补取、事后观点回顾和缺失日均无信号。",
            )
        else:
            out["warnings"].insert(
                0,
                "历史数据按可得时间重建，样本外指历史时间切分。首采前的修订无法还原，不能视为实际运行记录。",
            )
        if signal == "hot_and_rich":
            out["warnings"].insert(
                0, "取 PE 分位与宝妈指数的较低值。高分要求两者同时高，低分只需任一项低。"
            )
        if signal == "review":
            out["warnings"].insert(
                0, "本项用可证的公开发言时间做事后文本复盘，样本由事后选取，不能当作实时样本外证据。"
            )
        if signal == "fear":
            out["warnings"].append("交易情绪的因子覆盖随历史变化，另有三项对照可检验差异。")
        if signal == "frenzy":
            out["warnings"].insert(
                0, "只从首个有效分数日起划分样本。融资和小盘偏好反映交易行为，无法辨认账户身份。"
            )
        return out

    def independent(self, horizon=20, vintage="history", split=None):
        self._guard()
        frame = self.cohort(vintage)
        keys = [key for key in SIGNALS if key != "review"]
        ratio = split or self.cfg["split"]
        rows = independent(frame, keys, horizon=horizon, split=ratio)
        first = frame["frenzy"].first_valid_index()
        if first is not None and first != frame.index[0]:
            # Use the same signal clock as the event study, including for peer selection.
            i = keys.index("frenzy")
            rows[i] = independent(
                frame.loc[first:], keys, horizon=horizon, split=ratio
            )[i]
        return rows


class Research:
    def __init__(self, db, cfg):
        self.store, self.cfg = db, cfg
        self.lock = RLock()
        self.cache = {}

    def invalidate(self):
        with self.lock:
            self.cache.clear()

    def get(self, code=None):
        code = code or self.cfg["benchmark"]
        if code not in self.cfg["indices"]:
            raise ValueError("指数代码不在监控范围")
        with self.lock:
            stamp = now().isoformat()
            book = self.cache.get(code)
            if not book or book.cutoff[:16] != stamp[:16]:
                book = self.cache[code] = Book(self.store, code, self.cfg, stamp)
            return book

    def snapshot(self):
        for code in self.cfg["indices"]:
            book = self.get(code)
            if book.days:
                self.store.snapshot(
                    code,
                    book.asof,
                    {
                        "version": MODEL_VERSION,
                        "cutoff": book.cutoff,
                        "latest": book.latest,
                        "metrics": book.raw,
                        "trace": book.trace(book.asof),
                        "components": book.components,
                        "social": book.summary,
                        "alerts": book.alerts,
                        "parameters": self.cfg,
                    },
                )
        self.invalidate()
