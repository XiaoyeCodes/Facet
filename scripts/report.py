"""Recompute local descriptive and out-of-sample evidence. No provider access."""

import argparse
import csv
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prism import ai
from prism.db import Store
from prism.factors import SIGNALS
from prism.research import MODEL_VERSION, Research
from prism.settings import ROOT, now, settings
from scripts.reading import publish


def num(n, digits=2, suffix="", sign=False):
    if n is None:
        return "—"
    return f"{n:{'+' if sign else ''},.{digits}f}" + suffix


def pc(n):
    return num(n, 2, "%")


def table(headers, rows):
    def row(values):
        return "| " + " | ".join(str(x) if x is not None else "—" for x in values) + " |"

    return "\n".join([row(headers), row(["---"] * len(headers)), *(row(r) for r in rows)])


def interval(row, key="ci"):
    lo, hi = row[key + "_low"], row[key + "_high"]
    return f"{lo:+.2f} 至 {hi:+.2f}" if lo is not None and hi is not None else "—"


def stats(label, r):
    return [
        label,
        r["horizon"],
        r["n"],
        r["n_nonoverlap"],
        pc(r["mean_return"]),
        pc(r["median_return"]),
        pc(r["mean_drawdown"]),
        pc(r["mean_volatility"]),
        num(r["excess_return"]),
        interval(r),
        interval(r, "boot"),
    ]


def report(directory):
    stamp = now()
    cfg = settings()
    store = Store()
    repo = Research(store, cfg)
    b = repo.get()
    if not b.days or b.missing_days:
        raise ValueError("请先完成基准行情更新，修复交易日缺口后生成报告")
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / "实证检验.md"
    a = b.raw
    data = b.latest
    results = {}

    def run(key):
        if key not in results:
            results[key] = b.test(key)
        return results[key]

    def select(key, group, period="test", h=20):
        return next(
            r
            for r in run(key)["rows"]
            if r["group"] == group and r["period"] == period and r["horizon"] == h
        )

    def describe(key):
        r = select(key, "high")
        return f"{SIGNALS[key]}高分组共 {r['n']} 个交易日，去掉重叠后剩 {r['n_nonoverlap']} 个窗口。"

    main = run("fear")
    ref = select("fear", "eligible")
    high = select("fear", "high")
    low = select("fear", "low")
    scores = {h: b.independent(h) for h in (5, 20, 60)}
    regressions = {r["signal"]: r for r in scores[20]}
    valid = [r for r in scores[20] if r["status"] == "ok"]
    pos = [r for r in valid if r["delta_r2"] > 0]
    saved = b.test("fear", vintage="recorded")
    lev = cfg["alert_level"]
    lines = [
        "# 市场温度实证检验",
        f"本机计算于 {stamp:%Y-%m-%d %H:%M} 北京时间。{MODEL_VERSION}，基准为 {b.name}。最新有效收盘为 {b.asof}。本报告只读取本地数据库，不抓取新数据，不发送模型请求。",
        "## 先看证据边界",
        f"基准覆盖 {b.days[0]} 至 {b.asof}，共 {len(b.days):,} 个有收盘的交易日。依据公开可得时刻重建，历史时间切分为 {cfg['split']:.0%} 开发期和 {1 - cfg['split']:.0%} 样本外，样本外从 {main['split_date']} 开始。早期发布时刻含估计，首次采集前的修订不可还原。本机同日快照能提供 {saved['n_scores']} 个恐贪留痕信号日。",
        f"在默认高分门槛 {lev} 下，{describe('fear')}未来 20 日平均收益 {pc(high['mean_return'])}，平均最大回撤 {pc(high['mean_drawdown'])}。同指标可比日的两项均值分别为 {pc(ref['mean_return'])} 和 {pc(ref['mean_drawdown'])}。低分组均值分别为 {pc(low['mean_return'])} 和 {pc(low['mean_drawdown'])}。",
        f"控制价格和波动率后，恐贪指标的 20 日相对样本外 R² 增量为 {num(regressions['fear']['delta_r2'], 3, sign=True)} 个百分点。全部候选中 {len(valid)} 项可计算，{len(pos)} 项降低了样本外均方误差。即便增量为正也不能证明未来有效。下表保留无数据的行。",
        "## 四个指数的截面",
    ]
    rows = []
    coverage = {}
    for code in cfg["indices"]:
        book = repo.get(code)
        pe, pb = book.raw["pe"], book.raw["pb"]
        rows.append(
            [
                book.name,
                book.asof,
                len(book.days),
                len(book.missing_days),
                num(book.latest.get("close")),
                num(book.latest.get("fear")),
                pc(100 * book.latest["fear_coverage"]) if book.days else "—",
                num(pe["value"]),
                pc(pe["rank"]),
                num(pb["value"]),
                pb.get("day"),
                len(book.events),
            ]
        )
        coverage[code] = {
            "asof": book.asof,
            "n": len(book.days),
            "gaps": len(book.missing_days),
            "counts": book.counts,
            "sources": {k: v["count"] for k, v in book.raw.items()},
        }
    lines.extend(
        [
            table(
                [
                    "基准",
                    "收盘日",
                    "交易日",
                    "缺日",
                    "点位",
                    "恐贪分",
                    "有效权重",
                    "最新 PE",
                    "PE 分位",
                    "PB",
                    "PB 日期",
                    "跌段",
                ],
                rows,
            ),
            "各指数回测从可交易的发布阶段开始。使用价格指数，不含红利和交易费用。覆盖率是本次可得权重之和，早期未取得的宽度、换手率和融资没有补造。对照组仅用动量、低波动偏好与相对量。",
            "## 估值时点",
            f"最新滚动 PE 为 {num(a['pe']['value'])} 倍，估值所属日 {a['pe'].get('day', '—')}。前期 {a['pe'].get('n', 0)} 条可比记录中有 {a['pe'].get('less', 0)} 条更低、{a['pe'].get('equal', 0)} 条相同，中秩分位 {pc(a['pe']['rank'])}。到 {b.asof} 当日结束时，模型使用 {num(data['pe'])} 倍和 {pc(data['pe_rank'])} 的分位。最新同日股债收益率差为 {num(a['yield_gap']['value'], 3)} 个百分点。差值和估值分位只单列。",
            f"当前来源有 {a['pb']['count']} 条 PB 原始观测，分位为 {pc(a['pb']['rank'])}。另有 {len(b.archive)} 份独立月报。月报只用于事后核对，2018 年 11 月前后可比性存疑。表内空白不代表零。",
            table(
                [
                    "局部高点",
                    "首次触发",
                    "低点或暂低",
                    "跌幅",
                    "高前 20 日 PE",
                    "高点 PE",
                    "触发 PE",
                    "低点 PE",
                    "状态",
                ],
                [
                    [
                        e["peak"]["date"],
                        e["trigger"]["date"],
                        e["low"]["date"],
                        pc(e["loss"]),
                        num((e["pre"] or {}).get("pe")),
                        num(e["peak"]["pe"]),
                        num(e["trigger"]["pe"]),
                        num(e["low"]["pe"]),
                        "尚未结束" if e["open"] else e["recovery"]["date"],
                    ]
                    for e in b.events
                ],
            ),
            "## 交易恐贪分的样本外检验",
            "基准和信号均使用下一交易日收盘进入，随后持有相应交易日数。每一行以相同可用日期作对照。平均回撤是各窗口的最大回撤取均值，波动率是年化日对数收益标准差的均值。收益差与区间单位均为百分点，只针对收益。",
            table(
                [
                    "分组",
                    "后续日数",
                    "窗口数",
                    "无重叠",
                    "平均收益",
                    "中位收益",
                    "平均回撤",
                    "年化波动",
                    "收益差",
                    "HAC 95%",
                    "区块 95%",
                ],
                [
                    stats(label, select("fear", group, h=h))
                    for h in [5, 20, 60]
                    for group, label in [
                        ("high", f"≥{lev}"),
                        ("low", f"≤{100 - lev}"),
                        ("eligible", "可比日"),
                    ]
                ],
            ),
            "每组至少达到设置的非重叠窗口门槛才能解读。推断至少要求组内和余组各有 20 个非重叠窗口，区块重抽另有时长及分布限制。缺失区间表示不适用或数据未达标。重叠、样本筛选和多次比较均可能高估效果。",
            "## 门槛敏感性",
            table(
                [
                    "20 日分组",
                    "窗口数",
                    "无重叠",
                    "平均收益",
                    "平均回撤",
                    "年化波动",
                    "收益差",
                    "HAC 95%",
                    "区块 95%",
                ],
                [
                    [
                        ("≥" + str(int(r["threshold"])))
                        if r["group"] == "high"
                        else ("≤" + str(100 - int(r["threshold"]))),
                        r["n"],
                        r["n_nonoverlap"],
                        pc(r["mean_return"]),
                        pc(r["mean_drawdown"]),
                        pc(r["mean_volatility"]),
                        num(r["excess_return"]),
                        interval(r),
                        interval(r, "boot"),
                    ]
                    for r in main["sensitivity"]
                    if r["horizon"] == 20
                ],
            ),
            "## 开发期长短的敏感性",
            table(
                [
                    "开发期",
                    "样本外起点",
                    "20 日高分组数",
                    "无重叠",
                    "平均收益",
                    "平均回撤",
                    "收益差",
                    "相对 R² 增量",
                ],
                [split_summary(b, p) for p in (0.6, 0.7, 0.8)],
            ),
            "门槛与时间切分变化会改变覆盖人群及市场阶段。没有根据这些结果选择一个表现最好的设定。",
            "## 五个研究问题",
        ]
    )
    for question in (
        "小红书炒股讨论量暴增后，未来一个月市场表现如何？",
        "很多人表达梭哈意愿后，20 个交易日的回撤风险有变化吗？",
        "李大霄观点是否有反向参考价值？",
        "高估值叠加散户亢奋时，历史表现怎样？",
    ):
        response = ai.local_interpretation(*ai.context(b, question))
        lines.extend(
            [
                "### " + question,
                response.replace("[1]", "")
                .replace("[2]", "")
                .replace("[3]", "")
                .replace("\n", "\n\n")
                .strip(),
            ]
        )
    lines.extend(
        [
            "### 控制近期价格后，哪些指标有预测增量？",
            "三列增量为各期限的 100 × (1 − 增强模型样本外平方误差和 ÷ 价格基准样本外平方误差和)。正数表示相对误差降低。基准控制最近 1 日和 20 日收益及 20 日波动率。再控制仅加入开发期绝对相关最高的一项，可能改变有效样本。下表按固定顺序列出，不能按不同覆盖期直接排名。",
            table(
                [
                    "信号",
                    "5 日",
                    "20 日",
                    "60 日",
                    "20 日开发 / 样本外",
                    "无重叠",
                    "最相关信号",
                    "相关系数",
                    "再控制后 20 日",
                ],
                [
                    [
                        SIGNALS[r["signal"]],
                        *[num(scores[h][i]["delta_r2"], 3, sign=True) for h in (5, 20, 60)],
                        f"{r['n_train']} / {r['n_test']}",
                        r["n_nonoverlap"],
                        SIGNALS.get(r["peer"], "—"),
                        num(r["max_corr"], 3),
                        num((r["peer_test"] or {}).get("delta_r2"), 3, sign=True),
                    ]
                    for i, r in enumerate(scores[20])
                ],
            ),
            "事后抽取的观点回顾不参与独立预测，留痕样本可在积累后检验。再控制后的空白可能来自高度共线、共同历史不足或基准误差太小。",
            "## 复核办法",
            "在历史回测页选择同一指数、历史重建、同一分数门槛和切分，检查 5、20、60 日，下载分组和事件。使用留痕口径时回测会改用当晚真实保存的信号。方法可查[计算手册](../docs/indicators.md)、[回测说明](../docs/backtesting.md)及[研究依据](../docs/research.md)。",
            "本页由 scripts/report.py 使用本机真实记录重新计算。历史结果只供研究，不是个性化投资建议。",
        ]
    )
    # Recompute the entire prespecified grid, including all unsupported factors.
    # Leave price histories and individual event text in the local research store.
    comparison = []
    with (directory / "各指标检验.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = None
        for code in cfg["indices"]:
            book = repo.get(code)
            if len(book.days) < 3 or book.missing_days:
                continue
            for key, name in SIGNALS.items():
                study = run(key) if code == b.code else book.test(key)
                for row in study["rows"]:
                    if row["period"] != "test" or row["group"] not in ("high", "low", "eligible"):
                        continue
                    record = dict(
                        基准=book.name,
                        代码=code,
                        指标=name,
                        signal=key,
                        cutoff=book.asof,
                        start=study["split_date"],
                        threshold=study["threshold"],
                        vintage="review" if key == "review" else "history",
                        **row,
                    )
                    if not writer:
                        writer = csv.DictWriter(file, fieldnames=list(record))
                        writer.writeheader()
                    writer.writerow(record)
                    if key == "fear" and row["horizon"] == 20 and row["group"] == "high":
                        comparison.append(
                            [
                                book.name,
                                study["split_date"],
                                row["n"],
                                row["n_nonoverlap"],
                                pc(row["mean_return"]),
                                pc(row["mean_drawdown"]),
                                pc(row["mean_volatility"]),
                                num(row["excess_return"]),
                            ]
                        )
    lines.extend(
        [
            "## 跨指数对比",
            "逐个价格指数按自身可用交易日切分，沿用相同的恐贪高分门槛和 20 日观察期。样本外起点和成分覆盖不同，不能当作同期收益排名。",
            table(
                [
                    "基准",
                    "样本外起点",
                    "高分组数",
                    "无重叠",
                    "平均收益",
                    "平均回撤",
                    "年化波动",
                    "收益差",
                ],
                comparison,
            ),
            f"不足 {cfg['min_events']} 个非重叠窗口时只列观测，不解释方向。完整分组可查[各指标检验表](各指标检验.csv)。每个可检验基准均保留全部候选信号、三个持有期及高、低、可比日三组。无样本的行保留空统计量。",
        ]
    )
    text = "\n\n".join(lines) + "\n"
    dest.write_text(text, "utf-8")
    stats_only = {
        "generated": stamp.isoformat(),
        "version": MODEL_VERSION,
        "config": cfg,
        "data": coverage,
        "independent": scores,
        "study": {
            k: {i: v for i, v in report.items() if i != "events"} for k, report in results.items()
        },
    }
    (directory / "statistics.json").write_text(
        json.dumps(stats_only, ensure_ascii=False, indent=2, allow_nan=False), "utf-8"
    )
    publish(directory, text, stats_only)
    print(f"本机研究报告已写入 {dest.with_suffix('.html')} 和 {dest}。")


def split_summary(b, p):
    t = b.test("fear", split=p, horizons=(20,))
    r = next(x for x in t["rows"] if x["period"] == "test" and x["group"] == "high")
    inc = next(x for x in b.independent(20, split=p) if x["signal"] == "fear")
    return [
        pc(100 * p),
        t["split_date"],
        r["n"],
        r["n_nonoverlap"],
        pc(r["mean_return"]),
        pc(r["mean_drawdown"]),
        num(r["excess_return"]),
        num(inc["delta_r2"], 3, sign=True),
    ]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="从已有行情重算本机检验报告，不发起外部请求")
    cli.add_argument("--out", type=Path, default=ROOT / "artifacts")
    report(cli.parse_args().out)
