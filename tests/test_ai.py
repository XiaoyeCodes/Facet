"""In-memory question tests. No real provider environment, files, network or data store."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from prism import ai
from prism.factors import SIGNALS
from prism.validation import evaluate, independent


@pytest.fixture(autouse=True)
def provider(tmp_path, monkeypatch):
    # Replace module bindings instead of reading or saving any live provider variables.
    env = {"PRISM_DEEPSEEK_FILE": str(tmp_path / "absent.txt")}
    monkeypatch.setattr(ai, "os", SimpleNamespace(getenv=env.get))
    post = Mock(side_effect=AssertionError("unexpected provider call"))
    monkeypatch.setattr(ai.requests, "post", post)
    return env, post


@pytest.fixture
def book():
    rng = np.random.default_rng(690)
    n = 2400
    days = pd.bdate_range("2001-01-01", periods=n)
    frame = pd.DataFrame({"close": 100 * np.exp(rng.normal(0.0001, 0.012, n).cumsum())}, index=days)
    for key in ("fear", "pe_rank", "broad", "allin", "xhs", "xhs_volume"):
        frame[key] = rng.uniform(0, 100, n)
    frame["hot_and_rich"] = np.minimum(frame.pe_rank, frame.broad)
    frame["review"] = np.nan
    frame.loc[days[[99, 104, 472, 1420]], "review"] = [100.0, 95.0, 5.0, 55.0]
    dates = days.strftime("%Y-%m-%d").tolist()
    return SimpleNamespace(
        name="测试基准",
        asof=dates[-1],
        lag=0,
        days=dates,
        missing_days=[],
        latest=frame.iloc[-1].dropna().to_dict(),
        frame=frame,
        counts={k: int(frame[k].count()) if k in frame else 0 for k in SIGNALS},
        raw={"pe": dict(value=12.36, n=201, rank=30.0, day=dates[-2], url="unused-url"), "pb": {}},
        components=[{"name": "市场动量", "points": 6.5, "private": "raw-notes"}],
        opinion_summary={"verified": 7, "eligible": 5, "other": "private-text"},
        social=[
            dict(
                platform="xhs",
                date=dates[-1],
                count=15,
                authors=12,
                coverage=1,
                volume_change=25.0,
                truncated=False,
                evidence=["private-link"],
                source="raw-source",
            ),
            dict(platform="broad", date=dates[-1], count=48, authors=41, coverage=2, allin=12.5),
            dict(platform="xhs", date="2020-01-01", count=98765, authors=98000),
        ],
        test=Mock(side_effect=lambda key, horizons: evaluate(frame, key, horizons=horizons)),
        independent=Mock(
            side_effect=lambda h: independent(
                frame, ["fear", "pe_rank", "broad", "xhs", "view"], horizon=h
            )
        ),
    )


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("大量小红书讨论", "xhs_volume"),
        ("小红书炒股讨论量暴增后", "xhs_jump"),
        ("小红书新增作者翻倍", "xhs_authors"),
        ("小红书的情绪是否看多", "xhs"),
        ("大量用户表达梭哈意愿时，市场回撤风险是否上升？", "allin"),
        ("李大霄的观点是否具有反向参考价值？", "review"),
        ("李大霄严格留痕的观点呢", "view"),
        ("高估值叠加散户情绪亢奋时", "hot_and_rich"),
        ("ＰＥ＋情绪同时高", "hot_and_rich"),
        ("PE分位高时", "pe_rank"),
        ("PETTM", "pe_rank"),
        ("市净率", "pb_rank"),
        ("仅用三项交易情绪对照", "price_core"),
        ("市场宽度是否有独立预测力", "breadth_score"),
        ("股债收益率差分位", "yield_gap_rank"),
        ("VIX高位", "vix_rank"),
        ("恐贪指数", "fear"),
        ("单看交易活跃度", "activity_score"),
        ("换手", "turnover_score"),
        ("低波动偏好", "volatility_score"),
        ("动量", "momentum_score"),
        ("相对成交量", "volume_score"),
        ("综合市场温度", "temperature"),
    ],
)
def test_name_overrides_selection(q, expected):
    assert ai.select_signal(q, "weibo") == expected


@pytest.mark.parametrize(
    ("q", "h"),
    [
        ("五个交易日", 5),
        ("２０ 个交易日", 20),
        ("六十天", 60),
        ("5日", 5),
        ("20天", 20),
        ("60个交易日", 60),
        ("未来一周", 5),
        ("一个月", 20),
        ("一个季度", 60),
        ("15 日", 60),
        ("二十五日", 60),
        ("没有点名期限", 60),
    ],
)
def test_window_and_fallback_selection(book, q, h):
    key, actual, proof = ai.context(book, q, "pe_rank", 60)
    assert (key, actual, proof["[2]"]["未来交易日"]) == ("pe_rank", h, h)
    book.test.assert_called_once_with(key, horizons=(h,))


def test_review_only_describes_retrospective_evidence(book):
    key, h, p = ai.context(book, "李大霄是否反向？是否有独立预测力？")
    assert key == "review" and "[3]" not in p
    book.independent.assert_not_called()
    assert SIGNALS["review"] not in p["[1]"]["信号日已知分数"]
    assert p["[2]"]["事后选择偏差"] is True
    text = ai.local_interpretation(key, h, p)
    assert "已核验 7 条" in text and "严格留痕 0 日" in text and "回顾覆盖 4 日" in text
    assert "事后选样偏差" in text and "不能凭回顾样本认定" in text
    assert "偏多组（≥80 分） 2 日（非重叠 1 次）" in text
    assert "偏空组（≤20 分） 1 日" in text
    expected = p["[2]"]["回顾样本全期"]["high"]["mean_return"]
    assert f"{expected:+.2f}%" in text and "仅作描述" in text


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("李大霄是否反向", "没有同时具备可计分观点和完整后续行情的日期"),
        ("梭哈后回撤", "没有分数与后续价格路径均完整的可比日"),
    ],
)
def test_unfinished_events_do_not_become_zero_returns(book, q, expected):
    key = ai.select_signal(q)
    book.frame[key] = np.nan
    book.frame.loc[book.frame.index[-1], key] = 96.0
    book.counts[key] = 1
    text = ai.local_interpretation(*ai.context(book, q))
    assert expected in text and "平均收益" not in text and "None" not in text


@pytest.mark.parametrize("q", ["微博", "PB", "李大霄的留痕观点", "综合温度"])
def test_no_competing_winners_for_a_missing_signal(book, q):
    key, h, p = ai.context(book, q + "有没有独立预测力？")
    book.independent.assert_not_called()
    assert "[3]" not in p
    text = ai.local_interpretation(key, h, p)
    assert SIGNALS[key] in text and "0 个有效分数日" in text
    assert "独立预测力" in text and "恐惧与贪婪" not in text
    if key == "temperature":
        assert "暂停发布" in text
    if key == "view":
        assert "旧闻补录" in text


def test_xhs_only_includes_aggregates_from_the_signal_day(book):
    key, h, p = ai.context(book, "大量小红书讨论后，一个月表现如何？", horizon=5)
    assert (key, h) == ("xhs_volume", 20)
    text = ai.local_interpretation(key, h, p)
    assert "15 条" in text and "12 个账号" in text and "+25.00%" in text
    assert "不代表全平台人数或看多程度" in text
    assert "不检验单日增速" in text
    serialized = json.dumps(p, allow_nan=False)
    for excluded in ("private-link", "raw-source", "unused-url", "private-text", "raw-notes", "98765"):
        assert excluded not in serialized


def test_independent_authors_is_not_a_prediction_query(book):
    key, h, p = ai.context(book, "小红书有多少独立作者？")
    assert "[3]" not in p
    book.independent.assert_not_called()
    assert "12 个账号" in ai.local_interpretation(key, h, p)


def test_desktop_section_beats_stale_environment(provider, tmp_path):
    env, post = provider
    env["DEEPSEEK_API_KEY"] = "unused-environment"
    path = tmp_path / "explicit.txt"
    env["PRISM_DEEPSEEK_FILE"] = str(path)
    test_key = "sk-" + "x" * 24
    path.write_text(
        test_key
        + "\nhttps://api.deepseek.com\ndeepseek-flash\nhttps://example.invalid\n"
        + "sk-"
        + "z" * 24,
        "utf-8",
    )
    assert ai._config()[1] == test_key
    assert test_key not in json.dumps(ai.status())
    path.write_text("https://example.invalid\n" + "sk-" + "z" * 24, "utf-8")
    assert not ai.status()["configured"]
    post.assert_not_called()


@pytest.mark.parametrize(
    ("q", "note"),
    [
        ("大量小红书讨论后，一个月表现如何？", "信号日未收录该平台样本"),
        ("梭哈时回撤风险上升吗？", "无法判断回撤是否加深"),
    ],
)
def test_no_social_coverage_cannot_answer_with_another_series(book, q, note):
    key = ai.select_signal(q)
    book.social.clear()
    book.latest.pop(key)
    book.counts[key] = 0
    book.frame[key] = np.nan
    text = ai.local_interpretation(*ai.context(book, q))
    assert note in text and "0 个有效分数日" in text and "平均收益" not in text


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("很多人满仓时回撤如何？", "不能用梭哈意愿代替"),
        ("小红书都在梭哈时，市场的表现？", "无法据此判断单个平台"),
    ],
)
def test_no_substitution_for_unmeasured_allin_subgroups(book, q, expected):
    text = ai.local_interpretation(*ai.context(book, q))
    assert expected in text
    book.test.assert_not_called()


def test_allin_drawdown_difference_is_separate_from_return_interval(book):
    key, h, p = ai.context(book, "梭哈时回撤？5 日")
    data = p["[2]"]["样本外"]
    data["high"].update(mean_drawdown=-5.5, ci_low=-11.25, ci_high=8.75, excess_return=-1.25)
    data["eligible"]["mean_drawdown"] = -3.0
    text = ai.local_interpretation(key, h, p)
    assert "多平台" in text and "不能验证真实仓位" in text and "12.50%" in text
    assert "较可比日深 2.50 个百分点" in text and "回撤差没有置信区间" in text
    assert "-11.25 至 +8.75 个百分点，包含零" in text
    assert "平均收益差为 -1.25 个百分点" in text
    assert "低分组" in text and "平均年化波动率" in text


def test_asymmetric_joint_tails_and_insufficient_windows(book):
    key, h, p = ai.context(book, "高估值和散户情绪一起看 60 个交易日")
    data = p["[2]"]["样本外"]
    data["high"].update(n=7, n_nonoverlap=2, sufficient=False, ci_low=None, ci_high=None)
    text = ai.local_interpretation(key, h, p)
    assert "PE 分位与宝妈指数的较小值" in text and "低分只需任一项低" in text
    assert "7 日（非重叠 2 次），" in text and "不足 5 个非重叠窗口，仅作描述" in text
    assert "高分组较可比日的平均收益差" not in text
    assert "无法估计可靠区间" in text


def test_opposing_intervals_are_labeled_cautiously():
    text = ai._interval(
        "高分组",
        dict(sufficient=True, excess_return=2.0, ci_low=0.3, ci_high=5, boot_low=-0.4, boot_high=5.2),
    )
    assert "未包含零" in text and "包含零" in text and "敏感" in text


def test_release_snapshot_does_not_replace_the_signal(book):
    book.latest["pe_rank"] = None
    book.lag = 2
    key, h, p = ai.context(book, "PE分位如何？")
    text = ai.local_interpretation(key, h, p)
    assert "分数缺失" in text and "行情滞后 2 个交易日" in text
    assert f"最新观测为 {book.days[-2]} 的 PE 12.36 倍" in text
    assert "201 个观测" in text and "30.00% 分位" in text
    assert "估计值" in text and "实时验证" in text


@pytest.mark.parametrize("gap", [True, False])
def test_no_price_path_does_not_invoke_validation(book, gap):
    if gap:
        book.missing_days = [book.days[1]]
    else:
        book.days, book.asof = [], None
    key, h, p = ai.context(book, "哪些指标有独立预测力")
    text = ai.local_interpretation(key, h, p)
    assert ("交易日缺口" if gap else "不足三个") in text
    book.test.assert_not_called()
    book.independent.assert_not_called()


def test_independent_reports_both_coverages_and_no_cross_signal_ranking(book):
    def comparison(key, value, total, windows, **extra):
        return {
            **dict(
                signal=key,
                n_train=554,
                n_test=total,
                n_nonoverlap=windows,
                peer=None,
                n_common=0,
                max_corr=None,
                peer_test=None,
                status="ok",
                delta_r2=value,
            ),
            **extra,
        }

    rows = [
        comparison(
            "fear",
            -1.75,
            300,
            15,
            peer="xhs",
            max_corr=-0.92,
            n_common=160,
            peer_test=comparison("fear", None, 29, 3, status="insufficient"),
        ),
        comparison(
            "pe_rank",
            8.5,
            666,
            34,
            peer="broad",
            max_corr=0.52,
            n_common=451,
            peer_test=comparison("pe_rank", -0.2, 303, 16),
        ),
        comparison("view", None, 0, 0, status="constant"),
        comparison("allin", None, 55, 7, status="collinear"),
        comparison("review", 99.0, 660, 33),
    ]
    book.independent = Mock(return_value=rows)
    # Even an unavailable default should not suppress a general comparison.
    key, h, p = ai.context(book, "哪些指标具有独立预测能力，哪些只是重复反映市场涨跌？", signal="weibo")
    text = ai.local_interpretation(key, h, p)
    assert [r["指标"] for r in p["[3]"]] == [SIGNALS[r["signal"]] for r in rows[:-1]]
    assert "4 项中 2 项可估计，1 项降低" in text
    assert "1 日和 20 日收益、20 日波动率" in text
    assert text.index("-1.75（300 / 15）") < text.index("+8.50（666 / 34）")
    assert "相关 -0.92" in text and "样本不足或基准误差过小（29 / 3）" in text
    assert "-0.20（303 / 16）" in text and "开发期分数无变化" in text and "共线" in text
    assert "不宜据此排名" in text and "不能证明稳定预测力" in text
    assert "99.00" not in text and "前几项" not in text


def test_named_independent_matches_validation_on_synthetic_series(book):
    key, h, p = ai.context(book, "PE分位是否有独立预测力？20日")
    assert len(p["[3]"]) == 1
    r = p["[3]"][0]
    assert r["指标"] == SIGNALS["pe_rank"] and r["状态"] == r["再控制状态"] == "ok"
    assert r["样本外日数"] > r["非重叠"] > 0 and r["再控制非重叠"] > 0
    text = ai.local_interpretation(key, h, p)
    assert f"{r['增量百分点']:+.2f}（{r['样本外日数']} / {r['非重叠']}）" in text
    assert f"再控制{r['最相似']}" in text
    json.dumps(p, allow_nan=False)


def _reply(content):
    return SimpleNamespace(
        status_code=200, json=lambda: {"choices": [{"message": {"content": content}}]}
    )


def test_no_provider_retains_numeric_local_result(book, provider):
    _, post = provider
    key, h, p = ai.context(book, "梭哈时 20 日回撤")
    assert ai.status()["configured"] is False
    value, error = ai.answer("梭哈时 20 日回撤", p)
    assert value is None and "尚未完整配置" in error
    post.assert_not_called()
    assert "平均最大回撤" in ai.local_interpretation(key, h, p)


@pytest.mark.parametrize("custom", [True, False])
def test_provider_post_is_simulated_and_uses_only_aggregate_evidence(book, provider, custom):
    env, post = provider
    if custom:
        env.update(
            PRISM_AI_BASE="https://compatible.invalid/v1/",
            PRISM_AI_MODEL="model",
            PRISM_AI_KEY="synthetic-provider-token",
        )
    else:
        env.update(DEEPSEEK_API_KEY="synthetic-provider-token", DEEPSEEK_MODEL="test-model")
    post.side_effect = None
    post.return_value = _reply("  仅作描述。[2] ")
    q = "小红书讨论量变化？"
    _, _, p = ai.context(book, q)
    assert ai.answer(q, p) == ("仅作描述。[2]", None)
    kwargs = post.call_args.kwargs
    assert kwargs["allow_redirects"] is False and kwargs["timeout"] == (6, 55)
    assert kwargs["headers"]["Authorization"] == "Bearer synthetic-provider-token"
    assert post.call_args.args[0].endswith("/chat/completions")
    body = kwargs["json"]
    assert ("thinking" in body) is not custom
    system, user = body["messages"]
    assert system == {"role": "system", "content": ai.SYSTEM}
    assert "禁止按增量排名" in ai.SYSTEM and "不得用它判断回撤差" in ai.SYSTEM
    assert json.loads(user["content"]) == json.loads(json.dumps({"question": q, "evidence": p}))
    assert "synthetic-provider-token" not in str(body) + str(ai.status())


@pytest.mark.parametrize("failure", ["timeout", "malformed", "echo", "missing_ref", 401, 402, 429, 500])
def test_remote_error_does_not_disclose_details_or_damage_local_result(book, provider, failure):
    env, post = provider
    env["DEEPSEEK_API_KEY"] = "synthetic-provider-token"
    post.side_effect = None
    if failure == "timeout":
        post.side_effect = ai.requests.Timeout("private-debug-output")
    elif failure == "malformed":
        post.return_value = _reply(None)
    elif failure == "echo":
        post.return_value = _reply(env["DEEPSEEK_API_KEY"])
    elif failure == "missing_ref":
        post.return_value = _reply("无法查证的引用。[3]")
    else:
        post.return_value = SimpleNamespace(status_code=failure, text="private-debug-output")
    key, h, p = ai.context(book, "大量小红书讨论后 5 日")
    before = ai.local_interpretation(key, h, p)
    remote, error = ai.answer("大量小红书讨论后 5 日", p)
    assert remote is None and "已保留本地计算" in error
    assert "private-debug-output" not in error and "synthetic-provider-token" not in error
    assert ai.local_interpretation(key, h, p) == before and "平均收益" in before


def test_sensitive_question_or_invalid_provider_address_never_dispatched(provider):
    env, post = provider
    env["DEEPSEEK_API_KEY"] = "synthetic-provider-token"
    assert "阻止" in ai.answer("api_key=synthetic-test-value", {})[1]
    assert "阻止" in ai.answer("测试 synthetic-provider-token", {})[1]
    for url in (
        "http://example.invalid",
        "https://example.invalid/v1?x=test",
        "https://user@example.invalid",
    ):
        env.update(PRISM_AI_BASE=url, PRISM_AI_KEY="synthetic-provider-token", PRISM_AI_MODEL="test")
        assert not ai.status()["configured"]
        assert ai.answer("测试", {})[0] is None
    post.assert_not_called()
