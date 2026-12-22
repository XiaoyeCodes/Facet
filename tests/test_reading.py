"""Standalone research brief leaves unknowns blank and does not fetch external assets."""

import pytest

from scripts import reading


def test_report_escapes_table_and_prose():
    toc, body = reading.sections(
        "# 市场温度\n\n## <目录>\n\n### <测试>\n\n[例子](https://invalid.test) <script>\n\n"
        "| 组别 | 观测 |\n| --- | --- |\n| 样本 | <img src=x> |"
    )
    assert 'href="#s1"' in toc and "&lt;目录&gt;" in toc
    assert "<script>" not in body and "<img" not in body and "invalid.test" not in body
    assert "&lt;img src=x&gt;" in body and 'scope="row"' in body


def test_missing_results_are_never_filled_with_zero():
    group = {
        "horizon": 60,
        "period": "test",
        "n": 0,
        "n_nonoverlap": 0,
        "mean_return": None,
        "mean_drawdown": None,
        "mean_volatility": None,
        "ci_low": None,
    }
    rows = [dict(group, group=name) for name in ("low", "high", "eligible")]
    html = reading.panel(rows, 60, 90)
    assert html.count("<dd>—</dd>") == 3 and "高分 ≥ 90" in html and "低分 ≤ 10" in html
    assert html.count("<strong>—</strong>") == 3 and "未给出收益差置信区间" in html


def test_reader_rejects_malformed_table():
    with pytest.raises(ValueError, match="列数不一致"):
        reading.grid("| 组 | 回撤 |\n| --- | --- |\n| 1 |", "结果")
