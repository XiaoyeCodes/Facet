"""Loopback-only API for the research desk. Run with python -m prism."""

import base64
import csv
import hashlib
import io
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import ai
from .db import Store, dumps
from .factors import PLATFORMS, SIGNALS, UNITS
from .research import Research
from .settings import ROOT, now, settings
from .sources import opinions, retail, social
from .update import VAL_FIELDS, Updates, registry


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=650)
    code: str | None = None
    signal: str = "fear"
    horizon: int = 20
    remote: bool = False


def csv_file(name, keys, rows):
    def safe(x):
        if isinstance(x, (list, dict)):
            x = dumps(x)
        if isinstance(x, str) and x.lstrip().startswith(("=", "-", "+", "@", "\t", "\r")):
            return "'" + x
        return x

    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(keys)
    for r in rows:
        writer.writerow([safe(r.get(k)) for k in keys])
    return Response(
        out.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )


def create_app(db=None, cfg=None, auto=True):
    cfg = cfg or settings()
    db = db or Store()
    research = Research(db, cfg)
    updates = Updates(db, cfg, research.invalidate, research.snapshot)
    ai_lock = threading.Lock()
    page_source = (ROOT / "web" / "index.html").read_text("utf-8")
    mapping = re.search(r'<script type="importmap">(.*?)</script>', page_source, re.DOTALL)
    if not mapping:
        raise ValueError("网页缺少本地 Three.js 导入表")
    digest = base64.b64encode(hashlib.sha256(mapping[1].encode("utf-8")).digest()).decode("ascii")

    @asynccontextmanager
    async def lifespan(app):
        if auto:
            task = threading.Thread(target=updates.scheduler, daemon=True)
            task.start()
        yield
        updates.terminate.set()

    app = FastAPI(title="棱镜", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.research = research
    app.state.updates = updates
    app.add_middleware(GZipMiddleware, minimum_size=1600)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_protection(request, call_next):
        if request.url.path.startswith("/api/"):
            if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
                return JSONResponse({"detail": "请从本机研究页打开"}, 403)
            if request.method not in {"GET", "HEAD"}:
                origin = request.headers.get("origin")
                if request.headers.get("x-prism") != "local" or (
                    origin and origin.rstrip("/") != str(request.base_url).rstrip("/")
                ):
                    return JSONResponse({"detail": "拒绝跨站操作"}, 403)
                lim = 12 * 1024**2 if request.url.path.startswith("/api/import/") else 8192
                size = request.headers.get("content-length", "0")
                if not size.isdigit() or int(size) > lim or "transfer-encoding" in request.headers:
                    return JSONResponse({"detail": "请求过大，请分批导入"}, 413)
        result = await call_next(request)
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Referrer-Policy"] = "no-referrer"
        result.headers["X-Frame-Options"] = "DENY"
        result.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            f"script-src 'self' 'sha256-{digest}'; connect-src 'self'; font-src 'self'; "
            "worker-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        )
        result.headers["Cache-Control"] = (
            "public, max-age=86400" if request.url.path.startswith("/vendor/") else "no-store"
        )
        return result

    @app.exception_handler(ValueError)
    async def validation(request, error):
        return JSONResponse({"detail": str(error)[:240]}, status_code=422)

    @app.get("/api/meta")
    def meta():
        return {
            "application": "prism-ashare",
            "config": cfg,
            "units": UNITS,
            "signals": SIGNALS,
            "ai": ai.status(),
            "platforms": PLATFORMS,
            "version": "1.0",
            "now": now().isoformat(),
        }

    @app.get("/api/status")
    def status():
        return dict(
            updates.state,
            jobs=db.jobs(2),
            now=now().isoformat(),
            enabled=cfg["update_enabled"],
            daily=cfg["daily_time"],
        )

    @app.get("/api/overview")
    def overview(code: str | None = None):
        return research.get(code).dashboard()

    @app.get("/api/compare")
    def compare():
        return [research.get(code).compact() for code in cfg["indices"]]

    @app.get("/api/trends")
    def trends(code: str | None = None, length: int = Query(default=252, ge=0, le=18000)):
        focus = research.get(code)
        data = focus.history(length, ["close", "temperature", "fear", "broad", "frenzy"])
        dates = data["date"]
        curves = {}
        for key in cfg["indices"]:
            other = research.get(key)
            prices = other.history(0, ["close"])
            indexed = dict(zip(prices["date"], prices.get("close", [])))
            curves[key] = [indexed.get(d) for d in dates]
        start = next(
            (i for i in range(len(dates)) if all(values[i] for values in curves.values())), None
        )
        rebased = {
            key: [
                round((v / values[start] - 1) * 100, 5)
                if start is not None and i >= start and v
                else None
                for i, v in enumerate(values)
            ]
            for key, values in curves.items()
        }
        data.update(base=dates[start] if start is not None else None, relative=rebased)
        return data

    @app.get("/api/bottom")
    def bottom_report(code: str | None = None):
        return research.get(code).bottom_report

    @app.get("/api/history")
    def history(
        code: str | None = None,
        length: int = Query(default=252, ge=0, le=18000),
        fields: str = Query(default="", max_length=900),
    ):
        return research.get(code).history(length, fields.split(",") if fields else None)

    @app.get("/api/trace")
    def trace(date: str, code: str | None = None, vintage: str = "history"):
        b = research.get(code)
        if vintage == "recorded":
            return b.recorded_trace(date)
        if vintage != "history":
            raise ValueError("未知的记录方式")
        return b.trace(date)

    @app.get("/api/opinions")
    def statements(code: str | None = None):
        b = research.get(code)
        return {"items": b.opinions, "summary": b.opinion_summary}

    @app.get("/api/social")
    def posts(code: str | None = None):
        b = research.get(code)
        return {"items": b.social, "summary": b.summary}

    @app.post("/api/retail")
    def retail_report():
        try:
            return retail.fetch()
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from None

    @app.get("/api/sources")
    def sources():
        counts = db.stats()
        providers = registry()
        for key in counts.keys() - {x["id"] for x in providers}:
            providers.append(
                dict(
                    id=key,
                    name=key,
                    fields="用户授权序列",
                    access="本机导入",
                    notes="请按原始数据许可使用。",
                    frequency="手动",
                    url="",
                )
            )
        return {
            "items": [dict(r, stats=counts.get(r["id"])) for r in providers],
            "jobs": db.jobs(),
            "ai": ai.status(),
            "snapshots": db.query(
                "SELECT code,count(*) AS count,max(stamp) AS last FROM snapshots GROUP BY code"
            ),
        }

    @app.get("/api/backtest")
    def test(
        signal: str = "fear",
        code: str | None = None,
        vintage: str = "history",
        threshold: int = Query(default=cfg["alert_level"], ge=55, le=95),
        split: float = Query(default=cfg["split"], ge=0.4, le=0.9),
    ):
        b = research.get(code)
        result = b.test(signal, threshold, split, vintage=vintage)
        events = result.pop("events")
        result["n_events"] = len(events)
        result["events"] = sorted(
            [
                r
                for h in (5, 20, 60)
                for period in ("test", "train", "purged")
                for r in [x for x in events if x["horizon"] == h and x["period"] == period][-30:]
            ],
            key=lambda r: r["date"],
            reverse=True,
        )
        return result

    @app.get("/api/independent")
    def regression(
        code: str | None = None,
        horizon: int = 20,
        vintage: str = "history",
        split: float = Query(default=cfg["split"], ge=0.4, le=0.9),
    ):
        if horizon not in (5, 20, 60):
            raise ValueError("不支持的窗口")
        return research.get(code).independent(horizon, vintage, split)

    @app.post("/api/update")
    def refresh(full: bool = False):
        if not updates.start(full=full):
            raise HTTPException(409, "已有刷新任务进行中")
        return {"started": True}

    @app.get("/api/template/{kind}")
    def template(kind: str):
        columns = {
            "social": social.CSV_FIELDS,
            "opinions": opinions.CSV_FIELDS,
            "valuation": VAL_FIELDS,
        }.get(kind)
        if not columns:
            raise ValueError("模板不存在")
        return csv_file(kind + "-template", columns, [])

    @app.post("/api/import/{kind}")
    async def ingest(kind: str, request: Request):
        text = (await request.body()).decode("utf-8-sig", errors="strict")
        return await run_in_threadpool(updates.ingest, kind, text)

    @app.get("/api/export/{kind}")
    def export(
        kind: str,
        code: str | None = None,
        signal: str = "fear",
        threshold: int = Query(cfg["alert_level"], ge=55, le=95),
        split: float = Query(cfg["split"], ge=0.4, le=0.9),
        horizon: int = 20,
        vintage: str = "history",
        period: str = "test",
    ):
        b = research.get(code)
        if kind in ("bottom", "grid"):
            if period not in ("all", "train", "test") or horizon not in (5, 20, 60):
                raise ValueError("无效的回测区间或持有期")
            study = b.bottom_report
            if kind == "grid":
                study = study["grid"]
            rows = [
                dict(
                    code=b.code, strategy=r["strategy"], period=period, horizon=horizon,
                    **({"low": r["low"], "cap": r["cap"]} if kind == "grid" else {}),
                    **event,
                )
                for r in study["rows"]
                if r["period"] == period and r["horizon"] == horizon
                for event in r["events"]
            ]
            params = ["low", "cap"] if kind == "grid" else []
            keys = list(rows[0]) if rows else ["code", "strategy", "period", "horizon", *params, "date"]
        elif kind == "history":
            data = b.history(0)
            rows = [dict(zip(data.keys(), v)) for v in zip(*data.values())]
            keys = list(data)
        elif kind in ("events", "rows", "sensitivity"):
            values = b.test(signal, threshold, split, vintage=vintage)
            rows = [
                dict(
                    code=b.code,
                    signal=signal,
                    vintage=vintage,
                    split=split,
                    split_date=values["split_date"],
                    selected_threshold=threshold,
                    **r,
                )
                for r in values[kind]
            ]
            keys = (
                list(rows[0])
                if rows
                else ["code", "signal", "vintage", "date", "group", "horizon", "score"]
            )
        elif kind == "social":
            rows = b.social
            keys = list(dict.fromkeys(k for r in rows for k in r)) or [
                "date",
                "platform",
                "count",
                "score",
            ]
        elif kind == "archive":
            rows = b.archive_meta.get("items", [])
            keys = ["code", "series", "day", "value", "source", "url", "available", "seen"]
        elif kind == "opinions":
            rows = b.opinions
            keys = opinions.CSV_FIELDS + ["eligible"]
        elif kind == "snapshots":
            rows = db.query(
                "SELECT stamp,code,asof,data FROM snapshots WHERE code=? ORDER BY stamp", (b.code,)
            )
            keys = ["stamp", "code", "asof", "data"]
        elif kind == "independent" and horizon in (5, 20, 60):
            rows = [
                dict(code=b.code, vintage=vintage, split=split, **r)
                for r in b.independent(horizon, vintage, split)
            ]
            keys = list(rows[0]) if rows else ["signal"]
        else:
            raise ValueError("未知导出类型")
        return csv_file(f"{b.code}-{kind}", keys, rows)

    @app.get("/api/docs/{name}")
    def docs(name: str):
        if not re.fullmatch("[a-z0-9-]{2,48}", name):
            raise HTTPException(404)
        file = ROOT / "docs" / (name + ".md")
        if not file.is_file():
            raise HTTPException(404, "文档不存在")
        return PlainTextResponse(file.read_text(encoding="utf-8-sig"))

    @app.post("/api/ask")
    def ask(req: Question):
        if req.horizon not in (5, 20, 60) or req.signal not in SIGNALS or len(req.question.strip()) < 2:
            raise ValueError("请填写有效问题并选择窗口和指标")
        b = research.get(req.code)
        key, h, proof = ai.context(b, req.question.strip(), req.signal, req.horizon)
        text, error = None, None
        if req.remote:
            if not ai_lock.acquire(blocking=False):
                raise HTTPException(429, "已有模型请求，请稍后重试")
            try:
                text, error = ai.answer(req.question, proof)
            finally:
                ai_lock.release()
        return {
            "local": ai.local_interpretation(key, h, proof),
            "answer": text,
            "error": error,
            "signal": key,
            "horizon": h,
            "evidence": proof,
            "provider": ai.status(),
        }

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
    return app
