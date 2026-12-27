"""実行不能の診断と、条件を変える検証のテスト。"""

import pytest
from src.branch_bound import solve_branch_bound
from src.diagnose import Diagnosis, diagnose, frontier
from src.evaluate import (
    Scenario,
    apply_scenario,
    make_scenarios,
    rule_plan,
    run_sites,
    scaled_quotes,
)
from src.milp import solve_milp
from src.solver import CURRENT, Quote, read_quotes, solve

# 速い案は10時間・担当8分、遅い案は20時間・担当3分。
TWO_WAYS = [
    Quote("fast", "S", "T", "特急", 9, 10, 8, 0),
    Quote("slow", "S", "T", "通常", 1, 20, 3, 0),
]


@pytest.mark.parametrize(
    ("deadline", "limit", "expected"),
    [
        (10, 8, Diagnosis("手配可能", 0, 0)),
        (9, 8, Diagnosis("期限不足", 1, None)),
        (20, 2, Diagnosis("担当枠不足", None, 1)),
        (9, 2, Diagnosis("両方不足", None, None)),
        (15, 5, Diagnosis("組合せ不可", 5, 3)),
    ],
)
def test_diagnosis(deadline, limit, expected):
    """原因の五分類と緩和量を手計算と照合する。

    Parameters
    ----------
    deadline : int
        期限（時間）。
    limit : int
        担当枠（分）。
    expected : Diagnosis
        手計算の判定。
    """
    assert diagnose(TWO_WAYS, deadline, limit) == expected


def test_disconnected():
    """終点に届かない見積を接続なしと判定する。"""
    quotes = [Quote("a", "S", "A", "加工", 1, 1, 1, 0)]
    assert frontier(quotes) == []
    assert diagnose(quotes, 100, 100).status == "接続なし"


@pytest.mark.parametrize(("deadline", "limit"), [(40, 125), (28, 240), (64, 100)])
def test_relaxation_is_minimal(deadline, limit):
    """緩和量だけ緩めると手配でき、1単位少ないと手配できないことを確かめる。

    Parameters
    ----------
    deadline : int
        期限（時間）。
    limit : int
        担当枠（分）。
    """
    quotes = read_quotes()
    found = diagnose(quotes, deadline, limit)
    assert solve(quotes, deadline, limit)[0] is None
    assert found.extra_h is not None or found.extra_qa_min is not None
    if found.extra_h is not None:
        assert solve(quotes, deadline + found.extra_h, limit)[0]
        assert solve(quotes, deadline + found.extra_h - 1, limit)[0] is None
    if found.extra_qa_min is not None:
        assert solve(quotes, deadline, limit + found.extra_qa_min)[0]
        assert solve(quotes, deadline, limit + found.extra_qa_min - 1)[0] is None


def test_scenario():
    """乱数の再現性と、休止・混雑の反映を確かめる。"""
    assert make_scenarios(5) == make_scenarios(5)
    quotes = read_quotes()
    changed = apply_scenario(quotes, Scenario(1, 64, 240, ("P1",), ("M1",)))
    assert not any(q.to_state == "P1_in" for q in changed)
    before = {q.id: q.elapsed_h for q in quotes}
    after = {q.id: q.elapsed_h for q in changed}
    assert (before["R003"], after["R003"]) == (19, 29)
    assert after["R001"] == before["R001"]


def test_rule_matches_current():
    """現行ルールが基本条件で現行案を再現することを確かめる。"""
    assert rule_plan(read_quotes()) == tuple(CURRENT)


def test_milp_agrees():
    """別解法の最適と実行不能を小さな入力で照合する。"""
    assert solve_milp(TWO_WAYS, 20, 8) == ("最適", 1)
    assert solve_milp(TWO_WAYS, 15, 5) == ("実行不能", None)


@pytest.mark.parametrize(("deadline", "limit"), [(64, 240), (64, 180), (40, 125)])
def test_branch_bound_agrees(deadline, limit):
    """状態をまとめない分枝限定法と、最適値・実行不能の判定を照合する。

    Parameters
    ----------
    deadline : int
        期限（時間）。
    limit : int
        担当枠（分）。
    """
    quotes = read_quotes()
    plan, _ = solve(quotes, deadline, limit)
    assert solve_branch_bound(quotes, deadline, limit) == (
        plan.cost_yen if plan else None
    )


def test_finer_time_unit():
    """時間の刻みを細かくしても便間隔が同じ時間を表すことを確かめる。"""
    assert {q.interval_h for q in scaled_quotes(2, 12)} == {0, 96}


def test_branch_bound_dead_end():
    """先へ進めない拠点が残っていても、ほかの経路で解けることを確かめる。"""
    quotes = [*TWO_WAYS, Quote("end", "S", "A", "加工", 0, 1, 1, 0)]
    assert solve_branch_bound(quotes, 20, 8) == 1


def test_run_sites():
    """制約を厳しくする変化で、最小費用が下がらないことを確かめる。"""
    rows = run_sites()
    assert len(rows) == 48
    assert all(row["extra_yen"] is None or row["extra_yen"] >= 0 for row in rows)
