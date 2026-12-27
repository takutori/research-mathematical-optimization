"""手配モデルの境界条件と本題の回帰テスト。"""

from itertools import product

import pytest
from src.solver import CURRENT, ROOT, Plan, Quote, read_quotes, schedule, solve


def test_small_enumeration():
    """小グラフを全列挙し、便待ちと同額経路の集約を検証する。"""
    first = [Quote(str(t), "S", "A", "加工", 10, t, 1, 0) for t in (7, 8, 9)]
    last = [
        Quote("bus", "A", "T", "定期", 2, 1, 2, 8),
        Quote("car", "A", "T", "専用", 4, 1, 1, 0),
    ]
    quotes = last + first
    for deadline, limit in product((8, 9, 17), (1, 2, 3)):
        candidates = []
        for a, b in product(first, last):
            rows = schedule(quotes, [a.id, b.id])
            if rows[-1]["end_h"] <= deadline and rows[-1]["cumulative_qa_min"] <= limit:
                candidates.append(a.cost_yen + b.cost_yen)
        plan, _ = solve(quotes, deadline, limit)
        if candidates:
            assert plan.cost_yen == min(candidates)
            assert plan.count == candidates.count(min(candidates))
        else:
            assert plan is None
    assert schedule(quotes, ["8", "bus"])[1]["wait_h"] == 0
    assert schedule(quotes, ["9", "bus"])[1]["wait_h"] == 7


def test_infeasible():
    """納期だけが厳しいケースと品質枠の不足を区別する。"""
    quotes = [Quote("a", "S", "T", "集荷", 1, 10, 2, 0)]
    assert solve(quotes, 9, 2) == (None, 10)
    assert solve(quotes, 10, 1) == (None, None)
    assert solve(quotes, 10, 2) == (Plan(1, ("a",)), 10)


def test_order():
    """本題の各シナリオで原票から費用と両制約を検算する。"""
    quotes = read_quotes()
    assert len(schedule(quotes, CURRENT)) == 13
    without_p1 = [q for q in quotes if q.to_state != "P1_in"]
    for edges, limit, expected in [
        (quotes, 240, 94000),
        (without_p1, 240, 94000),
        (quotes, 180, 100000),
    ]:
        plan, _ = solve(edges, qa_limit=limit)
        rows = schedule(edges, plan.ids)
        assert len(rows) == 13
        assert sum(row["cost_yen"] for row in rows) == plan.cost_yen == expected
        assert rows[-1]["end_h"] <= 64
        assert rows[-1]["cumulative_qa_min"] <= limit
    with pytest.raises(ValueError):
        schedule(quotes, ["R003"])


def test_bad_data(tmp_path):
    """見積の欠損・負値・重複を拒否する。

    Parameters
    ----------
    tmp_path : pathlib.Path
        pytest が用意した一時フォルダ。
    """
    header, first = (ROOT / "quotes.csv").read_text(encoding="utf8").splitlines()[:2]
    path = tmp_path / "bad.csv"
    for data in (
        first + "\n" + first,
        first.replace("1000", ""),
        first.replace("1000", "-1"),
    ):
        path.write_text(header + "\n" + data, encoding="utf8")
        with pytest.raises(ValueError):
            read_quotes(path)
