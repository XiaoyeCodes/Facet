"""Playwright QA for a populated local desk. No external navigation or remote AI calls."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


def qa(url, exe, out):
    errors = []
    paths = ["overview", "social", "views", "valuation", "fear", "backtest", "sources", "ai"]
    steps = []
    info = {"layout": [], "checks": steps, "errors": errors}
    if out:
        out.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        binary = {"executable_path": exe} if exe else {}
        browser = pw.chromium.launch(
            headless=True, args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"], **binary
        )
        info["browser"] = browser.version
        page = browser.new_page(
            viewport={"width": 1440, "height": 960}, device_scale_factor=1, locale="zh-CN"
        )
        page.set_default_timeout(15000)
        page.on("pageerror", lambda e: errors.append(str(e)[:450]))
        page.on("console", lambda e: errors.append(e.text[:300]) if e.type == "error" else None)
        page.on(
            "response",
            lambda r: (
                errors.append(f"{urlparse(r.url).path} HTTP {r.status}") if r.status >= 400 else None
            ),
        )
        page.on(
            "request",
            lambda r: (
                errors.append("外部请求 " + urlparse(r.url).netloc)
                if urlparse(r.url).scheme in ("http", "https")
                and urlparse(r.url).hostname != "127.0.0.1"
                else None
            ),
        )

        def shot(name):
            if out:
                page.screenshot(path=out / (name + ".png"), animations="disabled")

        def settle(key):
            page.wait_for_selector(f"main.page-{key}:not([aria-busy]) .card")
            if key in ["overview", "views", "valuation", "fear"]:
                page.wait_for_selector(f"main.page-{key} .chart canvas")
            page.evaluate("()=>document.fonts.ready")
            page.wait_for_timeout(110)
            assert "未能显示本页" not in page.locator("main").inner_text(), key

        def see(key):
            if key == "home":
                page.goto(url + "/", wait_until="load")
                page.wait_for_selector(".facet-live .facet-webgl")
                page.wait_for_timeout(2600)
            else:
                page.evaluate("key=>location.hash=key", key)
                settle(key)

        def size(w, h):
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(180)

        def click(selector):
            page.locator(selector).first.click()

        def set_key(key, value):
            s = f'[data-set="{key}"]'
            if page.locator("select" + s).count():
                page.locator("select" + s).first.select_option(str(value))
            else:
                click(s + f'[data-value="{value}"]')
            page.wait_for_selector("main:not([aria-busy]) .card")
            page.wait_for_timeout(120)

        def act(action):
            click('[data-action="' + action + '"]')

        def check_layout(k, w, h):
            result = page.evaluate(
                """key=>{
              const xs = [...document.querySelectorAll("main .card,.panel-head,.title-row,.filter-row,.toolbar,.radar-group,.col,.metric,.daily,.nav-tools,#nav,.shell,#foot")].filter(e=>e.offsetWidth&&e.scrollWidth>e.clientWidth+3);
              return {page:key,width:innerWidth,height:innerHeight,scroll:document.body.scrollWidth,charts:document.querySelectorAll('main canvas').length,
                clipped:xs.map(e=>[e.className,e.clientWidth,e.scrollWidth]), top:document.querySelector('.board')?.getBoundingClientRect().bottom};
            }""",
                k,
            )
            info["layout"].append(result)
            if result["scroll"] > w + 1:
                errors.append(f"overflow {w}x{h} {k} {result['scroll']}")
            if result["clipped"]:
                errors.append(f"clipped {w} {k} {result['clipped']}")

        see("home")
        info["webgl"] = page.evaluate(
            "document.querySelector('.facet-webgl').getContext('webgl2').getParameter(7938)"
        )
        shot("01-home")
        click('.facet-hit [data-facet-action="terms"]')
        page.wait_for_selector(".facet-reading")
        page.wait_for_timeout(1100)
        page.keyboard.press("Escape")
        page.wait_for_timeout(1200)
        click('.facet-hit [data-facet-action="overview"]')
        settle("overview")
        page.mouse.move(2, 2)
        shot("02-overview")
        steps.append("真实 WebGL 释义、Esc 返回、点击进入总览")
        set_key("compactRange", 252)
        set_key("column", "fear")
        act("benchmark:000905")
        page.wait_for_selector('.quote-card h2:has-text("中证 500")')
        set_key("code", "000300")
        set_key("plot", "compare")
        set_key("trendRange", 756)
        page.wait_for_selector("[data-chart=history] canvas")
        act("alerts")
        page.wait_for_selector("#drawer[open]")
        page.keyboard.press("Escape")
        click('[data-action^="trace:"]')
        page.wait_for_selector('#drawer h3:has-text("历史分位复核")')
        page.keyboard.press("Escape")
        steps.append("指数切换、换图、跨指数比较、提醒、每日复核")
        see("valuation")
        set_key("valuationField", "pb")
        set_key("range", 0)
        set_key("valuationField", "pe")
        act("event:1")
        page.wait_for_function("""document.querySelector('select[data-set=event]').value==='1'""")
        assert page.locator("[data-chart=archive] canvas").count() == 1
        page.evaluate("scrollTo(0,0)")
        page.wait_for_timeout(650)
        shot("03-valuation")
        steps.append("估值口径切换、全历史、月报档案、下跌阶段")
        see("views")
        set_key("viewFilter", "eligible")
        if page.locator("[data-action=more]").count():
            act("more")
        click(".timeline details summary")
        assert page.locator(".timeline details[open]").count()
        act("test:review")
        settle("backtest")
        assert page.locator("select[data-set=signal]").input_value() == "review"
        set_key("period", "all")
        set_key("vintage", "recorded")
        assert page.locator("select[data-set=signal]").input_value() == "view"
        set_key("vintage", "history")
        set_key("period", "test")
        set_key("signal", "pe_rank")
        set_key("threshold", 75)
        set_key("split", "0.8")
        set_key("horizon", 60)
        assert "60 日表现" in page.locator("main").inner_text()
        set_key("period", "train")
        assert page.locator('main [data-action^="trace:"]').count() > 0
        steps.append("观点筛选、发言依据、历史 / 留痕、样本内外与阈值")
        set_key("period", "test")
        set_key("threshold", 80)
        set_key("split", "0.7")
        set_key("horizon", 20)
        set_key("signal", "fear")
        page.evaluate("scrollTo(0,0)")
        shot("04-backtest")
        see("social")
        act("v2ex")
        assert "V2EX" in page.locator(".page-social").inner_text()
        act("import:social")
        with page.expect_download() as download:
            click('a[href="/api/template/social"]')
        assert download.value.suggested_filename == "social-template.csv"
        assert b"post_id" in download.value.path().read_bytes()
        page.keyboard.press("Escape")
        act("test:xhs_jump")
        settle("backtest")
        assert page.locator("select[data-set=signal]").input_value() == "xhs_jump"
        with page.expect_download() as download:
            click('main a[href^="/api/export/rows"]')
        assert b"n_nonoverlap" in download.value.path().read_bytes()
        steps.append("V2EX 独立批次、下载空模板、小红书突增检验与结果导出")
        see("sources")
        click(".providers summary")
        assert page.locator(".providers details[open]").count()
        act("full")
        page.wait_for_selector("#drawer[open]")
        page.keyboard.press("Escape")
        for name in page.locator(".docs button").evaluate_all("nodes=>nodes.map(e=>e.dataset.action)"):
            act(name)
            page.wait_for_selector("#drawer .doc h3")
            page.keyboard.press("Escape")
        steps.append("数据源明细、补取确认取消、全部内置研究文档")
        see("ai")
        for i in range(5):
            if i:
                page.reload()
                settle("ai")
            act("prompt:" + str(i))
            assert page.locator("input[name=aiMode]:checked").input_value() == "local"
            click("#ask-form button[type=submit]")
            page.wait_for_selector("#answer .answer-body")
            assert "本地统计解读" in page.locator("#answer").inner_text()
            assert page.locator("#answer .answer-body").inner_text()
        steps.append("五个研究命题的本地问答，未调用外部模型")
        for w, h in [(1440, 960), (1280, 800), (1024, 768), (768, 1024), (390, 844), (320, 720)]:
            size(w, h)
            for key in paths:
                see(key)
                check_layout(key, w, h)
                if w == 390 and key == "overview":
                    shot("06-mobile-overview")
        size(390, 844)
        see("home")
        shot("05-mobile-home")
        click('.facet-hit [data-facet-action="fear"]')
        settle("fear")
        click(".brand")
        page.wait_for_selector(".facet-live .facet-webgl")
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_selector(".facet-static .facet-flat-card")
        click('.facet-static [data-facet-action="social"]')
        settle("social")
        steps.append("手机玻璃入口、返回主页和减动模式备用入口")
        browser.close()
    if out:
        (out / "browser-results.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2), "utf-8"
        )
    print(json.dumps({**info, "layout": len(info["layout"])}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="测试本机已取得真实行情的研究站，不发起对外请求。")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--exe", default=os.getenv("PRISM_BROWSER"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    qa("http://127.0.0.1:" + str(args.port), args.exe, args.out)
