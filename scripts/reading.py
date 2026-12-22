"""Build the single-file, offline reader for the generated research note. No remote resources."""

import re
from html import escape
from pathlib import Path

STYLES = Path(__file__).resolve().parents[1] / "web" / "report.css"


def inline(text):
    """Handle only the local references emitted by report.py. Never interpret arbitrary HTML."""
    return escape(re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text))


def grid(block, title):
    lines = [[inline(v.strip()) for v in line.strip("|").split("|")] for line in block.splitlines()]
    cells = "".join(f'<th scope="col">{value}</th>' for value in lines[0])
    body = []
    for row in lines[2:]:
        if len(row) != len(lines[0]):
            raise ValueError("报告表格的列数不一致")
        values = "".join(f"<td>{value}</td>" for value in row[1:])
        body.append(f'<tr><th scope="row">{row[0]}</th>{values}</tr>')
    return (
        f'<div tabindex="0" class="scroll" role="region" aria-label="{title}">'
        f"<table><thead><tr>{cells}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def sections(markdown):
    nav, body = [], []
    title = ""
    for block in re.split(r"\n\s*\n", markdown.strip()):
        block = block.strip()
        if block.startswith("# "):
            continue
        if block.startswith("## "):
            if nav:
                body.append("</section>")
            no, title = len(nav) + 1, inline(block[3:])
            nav.append(f'<a href="#s{no}"><span>{no:02}</span>{title}</a>')
            body.append(f'<section id="s{no}"><h2><span>{no:02}</span>{title}</h2>')
        elif block.startswith("### "):
            title = inline(block[4:])
            body.append(f"<h3>{title}</h3>")
        elif block.startswith("|"):
            body.append(grid(block, title))
        elif nav and block:
            body.append(f"<p>{inline(block)}</p>")
    if nav:
        body.append("</section>")
    return "".join(nav), "".join(body)


def percent(value, signed=False):
    if value is None:
        return "—"
    return f"{value:+.2f}%" if signed else f"{value:.2f}%"


def panel(rows, h, level):
    groups = {r["group"]: r for r in rows if r["horizon"] == h and r["period"] == "test"}
    selected = groups["high"]
    cards = [
        ("高分组平均收益", percent(selected["mean_return"], True)),
        ("平均最大回撤", percent(selected["mean_drawdown"])),
        ("平均年化波动率", percent(selected["mean_volatility"])),
        ("非重叠窗口 / 高分日", f"{selected['n_nonoverlap']:,} / {selected['n']:,}"),
    ]
    metrics = "".join(f"<div><dt>{name}</dt><dd>{value}</dd></div>" for name, value in cards)
    names = {"high": f"高分 ≥ {level}", "eligible": "可比日", "low": f"低分 ≤ {100 - level}"}
    scale = max([abs(groups[k]["mean_return"] or 0) for k in names] + [0.01])
    graph = []
    for key, label in names.items():
        r = groups[key]
        value = r["mean_return"]
        width = abs(value or 0) / scale * 49
        start = 50 - width if (value or 0) < 0 else 50
        line = f'<i style="left:{start:.4f}%;width:{width:.4f}%"></i>'
        graph.append(
            f'<div class="series {key}"><b>{label}</b><div class="axis" aria-hidden="true">{line}</div>'
            f"<strong>{percent(value, True)}</strong><small>{r['n']:,} 日</small></div>"
        )
    caution = ""
    if selected["ci_low"] is None:
        caution = "本组未给出收益差置信区间，不能据此确认方向。"
    return (
        f'<div class="panel p{h}"><dl>{metrics}</dl><h3>未来 {h} 个交易日的平均收益</h3>'
        f"{''.join(graph)}<p>竖线为零，各期限单独定标。均值保留重叠事件。{caution}</p></div>"
    )


def publish(directory, text, stats):
    cfg = stats["config"]
    code = cfg["benchmark"]
    label = escape(cfg["indices"][code])
    active = stats["study"]["fear"]
    method = escape(stats["version"])
    stamp = escape(stats["generated"][:16].replace("T", " "))
    date = escape(stats["data"][code]["asof"])
    start = escape(active["split_date"] or "—")
    toc, body = sections(text)
    options, panels = [], []
    for h in (5, 20, 60):
        checked = " checked" if h == 20 else ""
        options.append(
            f'<input type="radio" name="term" id="t{h}"{checked}><label for="t{h}">{h} 日</label>'
        )
        panels.append(panel(active["rows"], h, cfg["alert_level"]))
    contents = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>棱镜 · 市场温度实证检验 · {date}</title><style>{STYLES.read_text(encoding="utf-8")}</style></head>
<body id="top"><header><strong><i></i>Facet <em>棱镜</em></strong><span>研究存档　/　{date}</span></header>
<main><aside><a href="#top" class="up">市场温度实证检验 ↑</a><nav aria-label="目录">{toc}</nav>
<small>本机生成　{stamp}<br>北京时间　·　{method}</small></aside>
<article><div class="eyebrow">{label}　/　最新收盘 {date}</div>
<h1>市场温度实证检验</h1>
<p class="intro">下方比较交易恐贪分的样本外表现。综合温度另需足够的跨平台社交样本。横线表示缺少证据，不能当作零。</p>
<div class="feature"><h2>恐惧与贪婪 <span>样本外自 {start}</span></h2>
<div role="group" class="choice" aria-label="观察期">{"".join(options)}{"".join(panels)}</div></div>
{body}
<footer><span>本机生成　{stamp}　·　{method}</span><a href="#top">回到顶部 ↑</a></footer>
</article></main></body></html>"""
    (directory / "实证检验.html").write_text(contents, "utf-8")
