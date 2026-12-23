"""Local deployment boundary and cold start. No provider or user credentials."""

import csv
import io
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from prism import ai, app, db, settings
from scripts import check_env


@pytest.fixture
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "HOME", tmp_path)
    env = {
        "PRISM_DEEPSEEK_FILE": str(tmp_path / "absent.txt"),
        "DEEPSEEK_API_KEY": "isolated-unit-test-key",
    }
    monkeypatch.setattr(ai, "os", SimpleNamespace(getenv=env.get))
    monkeypatch.setattr(
        ai.requests, "post", Mock(side_effect=AssertionError("unexpected provider call"))
    )
    cfg = settings.settings()
    cfg["update_enabled"] = False
    with TestClient(app.create_app(db.Store(tmp_path), cfg, auto=False)) as client:
        yield client


def test_cold_status_and_metadata_are_offline(clean):
    meta = clean.get("/api/meta")
    assert meta.status_code == 200 and meta.json()["application"] == "prism-ashare"
    assert "isolated-unit-test-key" not in meta.text
    assert not clean.get("/api/status").json()["enabled"]
    overview = clean.get("/api/overview").json()
    assert overview["asof"] is None and not overview["latest"] and len(overview["alerts"]) == 1
    assert clean.get("/api/trends").json()["base"] is None
    assert clean.get("/api/history").json()["date"] == []
    study = clean.get("/api/bottom").json()
    assert study["asof"] is None and len(study["rows"]) == 54
    assert all(not r["events"] and r["mean_return"] is None for r in study["rows"])
    assert clean.get("/api/export/bottom?period=test&horizon=5").status_code == 200
    assert clean.get("/api/export/bottom?period=bad").status_code == 422
    assert len(study["grid"]["rows"]) == 81
    assert "low,cap" in clean.get("/api/export/grid?period=train&horizon=60").text
    assert clean.get("/api/export/grid?horizon=7").status_code == 422
    assert not clean.get("/api/social").json()["items"]
    assert clean.get("/api/trace?date=2008-01-01").status_code == 422
    assert clean.get("/api/backtest").status_code == 422
    result = clean.post("/api/ask", headers={"x-prism": "local"}, json={"question": "当前指数是多少？"})
    assert (
        result.status_code == 200 and not result.json()["answer"] and "不足" in result.json()["local"]
    )


def test_retail_requires_local_post(clean, monkeypatch):
    data = {"items": [], "asof": "2025-12"}
    monkeypatch.setattr(app.retail, "fetch", lambda: data)
    assert clean.get("/api/retail").status_code in (404, 405)
    assert clean.post("/api/retail", json={}).status_code == 403
    assert clean.post("/api/retail", headers={"x-prism": "local"}, json={}).json() == data


def test_web_assets_are_self_contained(clean):
    for path in (
        "/",
        "/hero.js",
        "/main.js",
        "/bottom.js",
        "/vendor/three/three.module.js",
        "/vendor/three/addons/environments/RoomEnvironment.js",
        "/vendor/inter-variable.woff2",
        "/vendor/echarts.min.js",
    ):
        res = clean.get(path)
        assert res.status_code == 200
        policy = res.headers["content-security-policy"]
        assert (
            "script-src 'self' 'sha256-" in policy and "script-src 'self' 'unsafe-inline'" not in policy
        )
        assert "frame-ancestors 'none'" in policy
        assert res.headers["x-frame-options"] == "DENY"
    assert "isolated-unit-test-key" not in clean.get("/api/sources").text
    for name in (
        "indicators",
        "sentiment",
        "market-sources",
        "opinion-sources",
        "research",
        "valuation-sources",
        "social-sources",
        "social-datasets",
        "pb-archive",
        "ai",
        "data-dictionary",
        "backtesting",
        "bottom",
        "bond",
        "setup",
    ):
        assert clean.get("/api/docs/" + name).text.startswith("# ")


def test_origin_and_request_guards(clean):
    assert clean.post("/api/update").status_code == 403
    assert (
        clean.post(
            "/api/update", headers={"X-Prism": "local", "Origin": "https://example.invalid"}
        ).status_code
        == 403
    )
    assert clean.get("/api/status", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert clean.get("/api/status", headers={"Host": "example.invalid"}).status_code == 400
    assert clean.get("/api/history?length=9999999").status_code == 422
    assert clean.get("/api/overview?code=no-such-code").status_code == 422
    assert clean.post("/api/ask", headers={"X-Prism": "local"}, content=b" " * 9000).status_code == 413
    for path in [
        "/.runtime/prism.sqlite",
        "/config/defaults.json",
        "/prism/ai.py",
        "/api/docs/unknown",
        "/api/docs/fake.name",
        "/.env",
        "/data/opinions_curated.csv",
    ]:
        assert clean.get(path).status_code == 404


def test_export_neutralizes_spreadsheet_formulas():
    data = app.csv_file(
        "test", ["value"], [{"value": v} for v in ["=1+1", " +2", "-text", "@cmd", "normal", -3.4]]
    )
    values = [r[0] for r in csv.reader(io.StringIO(data.body.decode("utf-8-sig")))][1:]
    assert values == ["'=1+1", "' +2", "'-text", "'@cmd", "normal", "-3.4"]


def test_existing_server_opens_local_page_without_restarting(monkeypatch):
    monkeypatch.setattr(
        check_env,
        "sys",
        SimpleNamespace(
            prefix="venv",
            base_prefix="base",
            maxsize=2**63 - 1,
            version_info=(3, 12, 10),
            argv=[],
            exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
        ),
    )
    probe = Mock()
    probe.bind.side_effect = OSError("occupied")
    import contextlib

    monkeypatch.setattr(
        check_env,
        "socket",
        SimpleNamespace(socket=lambda *args: contextlib.nullcontext(probe), AF_INET=2, SOCK_STREAM=1),
    )
    conn = Mock()
    conn.getresponse.return_value.status = 200
    conn.getresponse.return_value.read.return_value = b'{"application":"prism-ashare"}'
    monkeypatch.setattr(check_env, "HTTPConnection", lambda *a, **k: conn)
    launch = Mock()
    monkeypatch.setattr(check_env, "webbrowser", SimpleNamespace(open=launch))
    with pytest.raises(SystemExit) as status:
        check_env.main()
    assert status.value.code == 10
    launch.assert_called_once_with("http://127.0.0.1:8767/")
    conn.getresponse.return_value.read.return_value = b'{"application":"unrelated"}'
    with pytest.raises(SystemExit) as other:
        check_env.main()
    assert other.value.code != 10 and launch.call_count == 1
