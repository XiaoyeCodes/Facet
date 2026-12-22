"""The secondary audit uses only exported values and the close tape."""

import math
from statistics import stdev

import pytest

from scripts import audit_report


def test_reprice_uses_later_high_watermark_and_sample_volatility():
    result = audit_report.reprice([100, 120, 90, 108])
    expected_vol = 100 * math.sqrt(252) * stdev([math.log(1.2), math.log(0.75), math.log(1.2)])
    assert result == pytest.approx((8, -25, expected_vol))


@pytest.fixture
def group():
    row = {
        "代码": "000300",
        "signal": "fear",
        "group": "high",
        "horizon": "5",
        "threshold": "80",
        "n": "3",
        "n_nonoverlap": "2",
        "mean_return": "2",
        "median_return": "3",
        "mean_drawdown": "-5",
        "mean_volatility": "22",
        "win_rate": str(200 / 3),
        "nonoverlap_return": "3.5",
        "excess_return": "1",
        "overlap_pct": str(100 / 3),
    }
    history = {"fear": [80, 90, None, 79, None, 81, None]}
    paths = {0: (4, -4, 20), 1: (-1, -6, 22), 2: (100, 0, 1), 3: (-2, -9, 11), 5: (3, -5, 24)}
    return row, history, paths


def test_audit_preserves_threshold_excludes_gaps_and_allows_shared_endpoint(group):
    assert audit_report.audit_group(*group) == 1


@pytest.mark.parametrize("field", ["n_nonoverlap", "mean_return", "mean_drawdown", "mean_volatility"])
def test_audit_reports_a_corrupted_measure(group, field):
    group[0][field] = "0"
    with pytest.raises(ValueError, match=field):
        audit_report.audit_group(*group)


def test_audit_does_not_treat_empty_group_as_zero_return(group):
    row, history, paths = group
    row.update(group="low", n="0", n_nonoverlap="0", mean_return="0")
    with pytest.raises(ValueError, match="mean_return"):
        audit_report.audit_group(row, history, paths)
