"""串行写库，按源容错。最多同时运行三个互不相干的公共数据下载。"""

import csv
import io
import math
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from .settings import BJT, instant, now
from .sources import bond, market, pb_archive, social, valuation

VAL_FIELDS = ["code", "series", "date", "value", "available_at", "source", "url"]

EXTERNAL = [
    dict(
        id="qieman",
        name="且慢 · 指数估值",
        url="https://qieman.com/idx-eval",
        fields="估值倍数、十年分位与 ROE",
        frequency="交易日 20:00",
        access="人工比对",
        notes="无登录浏览器可见估值表。与中证的窗口和计算规则未确认一致，未拼接。",
    ),
    dict(
        id="xueqiu",
        name="雪球专栏",
        url="https://www.xueqiu.com/3079173340/column",
        fields="作者观点（候选）",
        frequency="不定期",
        access="访问受限",
        notes="实查返回访问提示，未绕过。没有取得可核验正文，不参与打分。",
    ),
]


def validate_val(text, cfg):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames != VAL_FIELDS:
        raise ValueError("估值表头需与模板一致")
    seen, rows = set(), []
    for n, row in enumerate(reader, start=2):
        try:
            key, code = row["series"], row["code"]
            v = float(row["value"])
            d = date.fromisoformat(row["date"]).isoformat()
            t = instant(row["available_at"])
            url = urlsplit(row["url"])
            if not (
                code in cfg["indices"]
                and key in ("pe", "pb")
                and 0 < v < 1e6
                and math.isfinite(v)
                and d <= t[:10]
                and t <= now().isoformat()
                and re.fullmatch("import_[a-zA-Z0-9_]{1,28}", row["source"])
                and url.scheme == "https"
                and url.hostname
                and not url.username
                and not url.query
                and len(row["url"]) <= 500
                and None not in row
            ):
                raise ValueError
            ident = (code, key, d, row["source"])
            if ident in seen:
                raise ValueError
            rows.append(dict(row, value=v, date=d, available_at=t))
            seen.add(ident)
        except (TypeError, ValueError, KeyError):
            raise ValueError(f"估值第 {n} 行不合法或重复，请核对来源、链接和时间") from None
    return rows


def registry():
    from .sources import opinions

    sources = (
        valuation.SOURCES
        + market.SOURCES
        + bond.SOURCES
        + pb_archive.SOURCES
        + social.SOURCES
        + opinions.SOURCES
        + EXTERNAL
    )
    return list({s["id"]: s for s in sources}.values())


class Updates:
    def __init__(self, store, cfg, invalidate=lambda: None, snapshot=lambda: None):
        self.db, self.cfg = store, cfg
        self.invalidate, self.snapshot = invalidate, snapshot
        self.lock = threading.Lock()
        self.state = {"running": False, "step": "", "done": 0, "total": 0}
        self.terminate = threading.Event()

    def _since(self, code, series, full):
        if full:
            return self.cfg["start"]
        rows = self.db.query(
            """SELECT max(day) AS day FROM obs
            WHERE code=? AND series=? AND source NOT LIKE 'import_%'""",
            (code, series),
        )
        day = rows[0]["day"]
        if not day:
            return self.cfg["start"]
        overlap = 40 if (code == "000852" and series == "close") else 10
        return max(self.cfg["start"], (date.fromisoformat(day) - timedelta(days=overlap)).isoformat())

    def _tasks(self, full):
        from .sources import opinions

        end = now().date().isoformat()
        yield (
            "中证指数 / 日行情",
            "quotes",
            valuation.fetch,
            [(c, self._since(c, "close", full), end) for c in self.cfg["indices"]],
        )
        yield (
            "融资与海外波动率",
            "quotes",
            market.fetch,
            [("ALL", min(self._since("ALL", k, full) for k in ("margin_buy", "vix")), end)],
        )
        yield "中债国债收益率", "quotes", bond.fetch, [("ALL", self._since("ALL", "bond10", full), end)]
        yield "社交公开样本", "social", social.fetch, [()]
        yield "公开观点时间线", "opinions", opinions.fetch, [()]
        yield "中证月报 · 独立档案", "quotes", pb_archive.fetch, [("000300", self.cfg["start"], end)]
        yield (
            "中证指数日报",
            "quotes",
            market.fetch,
            [(c, self._since(c, "turnover", full), end) for c in self.cfg["indices"] if c != "000001"],
        )

    def start(self, *, full=False, background=True, name="手动刷新"):
        if not self.lock.acquire(blocking=False):
            return False
        self.state = dict(running=True, step="连接公开来源", done=0, total=0, started=now().isoformat())
        if background:
            threading.Thread(target=self._execute, args=(full, name), daemon=True).start()
        else:
            self._execute(full, name)
        return True

    def _execute(self, full, name):
        n = inserted = 0
        warnings = []
        job = None
        try:
            job = self.db.begin(name)
            tasks = list(self._tasks(full))
            self.state["total"] = sum(len(a) for _, _, _, a in tasks)

            def group(label, kind, fetch, args):
                nonlocal inserted, n
                # Do not request the same daily report once for each constituent index in parallel.
                for options in args:
                    if self.terminate.is_set():
                        break
                    detail = f"{label} {options[0] if options else ''}".strip()
                    self.state["step"] = detail
                    try:
                        batch = fetch(*options)
                        rows = batch["rows"]
                        count = self.db.save(kind, rows, job)
                        with progress:
                            inserted += count
                            n += len(rows)
                            warnings.extend(f"{detail} · {w}" for w in batch.get("warnings", []))
                        if count:
                            self.invalidate()
                    except Exception as exc:
                        # Never put provider headers, credentials, raw text, or query strings in a job.
                        with progress:
                            warnings.append(f"{detail} · {type(exc).__name__}，本次未覆盖，保留历史。")
                    finally:
                        with progress:
                            self.state["done"] += 1

            progress = threading.Lock()
            with ThreadPoolExecutor(max_workers=3) as pool:
                remaining = {pool.submit(group, *t): t[0] for t in tasks}
                for f in as_completed(remaining.copy()):
                    f.result()
                    remaining.pop(f, None)
                    self.state["step"] = "、".join(remaining.values()) or "保存当日快照"
            if self.terminate.is_set():
                warnings.append("本次进程已停止，保留完成部分。")
            self.invalidate()
            self.snapshot()
        except Exception as e:
            warnings.append(f"更新未完成（{type(e).__name__}），已有数据保留。")
        finally:
            try:
                if job is not None:
                    self.db.finish(job, n, inserted, warnings)
            finally:
                self.state.update(running=False, step="", finished=now().isoformat(), added=inserted)
                self.lock.release()

    def ingest(self, kind, text):
        from .sources import opinions

        if kind == "social":
            rows = social.parse_csv(text)
        elif kind == "opinions":
            rows = opinions.parse_csv(text)
        elif kind == "valuation":
            rows = validate_val(text, self.cfg)
        else:
            raise ValueError("模板不存在")
        if not 1 <= len(rows) <= 100000:
            raise ValueError("每批应包含 1 到 100000 条样本")
        if not self.lock.acquire(blocking=False):
            raise ValueError("正在更新，请稍后再导入")
        try:
            job = self.db.begin("CSV · " + kind)
            try:
                added = self.db.save("quotes" if kind == "valuation" else kind, rows, job)
            except Exception:
                self.db.finish(job, 0, 0, ["导入失败，已回滚整批。"])
                raise
            self.db.finish(job, len(rows), added, [])
            self.invalidate()
            self.snapshot()
            return {
                "n": len(rows),
                "inserted": added,
                "sources": sorted(set(r["source"] for r in rows)),
            }
        finally:
            self.lock.release()

    def should_run(self, at=None):
        at = at or now()
        t = datetime.strptime(self.cfg["daily_time"], "%H:%M").time()
        today = datetime.combine(at.date(), t, tzinfo=BJT)
        due = today if at >= today else today - timedelta(days=1)
        # Backfill the latest missed slot once at service launch. Do not treat a CSV job as a fetch.
        latest = self.db.query(
            "SELECT max(started) AS at FROM jobs WHERE name NOT LIKE 'CSV%' AND finished IS NOT NULL"
        )[0]["at"]
        return latest is None or latest < due.isoformat()

    def scheduler(self):
        if not self.cfg["update_enabled"]:
            return
        while not self.terminate.is_set():
            if not self.lock.locked() and self.should_run():
                self.start(name="每日采集")
            self.terminate.wait(45)
