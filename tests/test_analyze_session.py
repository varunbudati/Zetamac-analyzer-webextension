import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest  # noqa: E402

import zetamac_core as core  # noqa: E402
import zetamac_insights as zi  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures")


@pytest.fixture
def session():
    s = core.parse_session(os.path.join(FIXTURES, "zetamac_timed.md"))
    s["index"] = 0
    return s


@pytest.fixture
def baselines(session):
    return zi.build_baselines(session["problems"])


def test_empty_session_returns_none(baselines):
    assert zi.analyze_session({"problems": []}, baselines) is None


def test_row_count_and_totals(session, baselines):
    a = zi.analyze_session(session, baselines)
    assert len(a["rows"]) == 6
    assert a["score"] == 6
    assert a["fastest_ms"] == 1500.0
    assert a["slowest_ms"] == 4000.0
    assert a["median_ms"] == 2250.0  # times: 1.5 2.0 2.0 2.5 3.0 4.0
    assert a["rows"][-1]["cum_ms"] == 15000.0
    assert a["dead_time_ms"] == 120000.0 - 15000.0


def test_par_falls_back_to_global_median_with_small_history(session, baselines):
    a = zi.analyze_session(session, baselines)
    assert all(r["par_source"] == "global" for r in a["rows"])
    assert all(r["par_ms"] == 2250.0 for r in a["rows"])
    assert a["rows"][2]["delta_ms"] == 4000.0 - 2250.0
    assert a["lost_ms"] == sum(r["lost_ms"] for r in a["rows"])


def test_stalls_use_twice_the_median(session, baselines):
    a = zi.analyze_session(session, baselines)
    assert a["stall_count"] == 0  # stall line 4500ms, slowest answer 4000ms
    slow = dict(session)
    slow["problems"] = [dict(p) for p in session["problems"]]
    slow["problems"][2]["ms"] = 9000.0
    a2 = zi.analyze_session(slow, baselines)
    assert a2["stall_count"] == 1
    assert a2["stalls"][0]["n"] == 3


def test_operation_breakdown(session, baselines):
    a = zi.analyze_session(session, baselines)
    assert set(a["op_rows"]) == {"addition", "multiplication", "division", "subtraction"}
    assert a["op_rows"]["addition"]["count"] == 2
    assert a["op_rows"]["multiplication"]["share"] == pytest.approx(2 / 6)


def test_keystroke_averages_ignore_missing_cells(session, baselines):
    a = zi.analyze_session(session, baselines)
    assert a["has_keystrokes"] is True
    # five rows carry think/type values: 1.0 1.8 3.0 1.5 1.5 and 0.5 0.7 1.0 0.5 0.5
    assert a["think_avg_ms"] == pytest.approx(1760.0)
    assert a["type_avg_ms"] == pytest.approx(640.0)
    assert a["fixes"] == 1


def test_splits_cover_the_clock(session, baselines):
    a = zi.analyze_session(session, baselines)
    assert len(a["splits"]) == 4  # 120s in 30s blocks
    assert sum(b["count"] for b in a["splits"]) == 6


def test_best_streak_counts_runs_at_or_under_median(session, baselines):
    a = zi.analyze_session(session, baselines)
    # In order: 1.5 2.5 4.0 2.0 3.0 2.0 against a 2.25 median, so no two in a row.
    assert a["best_streak"] == 1
