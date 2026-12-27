"""求解・診断・検証用データの作り方を、手計算と全列挙で確かめる。"""

from dataclasses import replace

import pytest
from src.diagnose import diagnose
from src.evaluate import (
    available,
    average_plan,
    enumerate_best,
    make_scenarios,
    scaled_services,
    stretch,
)
from src.solver import Service, departure, evaluate, read_services, search, solve

# 問題文の小例。定期集荷は20%の確率で2日遅れ、船は4日ごとに出る。
SMALL = [
    Service("A1", "S", "A", "定期集荷", 10, 1, 0, 0, ((1, 0.8), (3, 0.2))),
    Service("A2", "S", "A", "専用集荷", 15, 2, 0, 0, ((1, 1.0),)),
    Service("B1", "A", "T", "船", 20, 5, 4, 2, ((5, 0.9), (7, 0.1))),
    Service("B2", "A", "T", "航空", 60, 50, 0, 0, ((1, 1.0),)),
]


@pytest.mark.parametrize(
    ("ready", "expected"), [(0, 2), (2, 2), (3, 6), (6, 6), (7, 10)]
)
def test_departure(ready, expected):
    """出発日ちょうどなら乗れ、過ぎれば次の便になることを確かめる。

    Parameters
    ----------
    ready : int
        準備ができた日。
    expected : int
        出発日。
    """
    assert departure(SMALL[2], ready) == expected


@pytest.mark.parametrize(
    ("target", "limit", "ids"),
    [
        (0.8, 100, ("A1", "B1")),
        (0.81, 100, ("A2", "B1")),
        (1.0, 100, ("A2", "B1")),
        (0.8, 6, ("A1", "B1")),
        (0.81, 6, None),
    ],
)
def test_small_case(target, limit, ids):
    """目標と排出枠の境界で、手計算どおりの案が選ばれることを確かめる。

    Parameters
    ----------
    target : float
        目標の遵守確率。
    limit : int
        排出枠。
    ids : tuple of str or None
        期待する手配。
    """
    plan = solve(SMALL, 0, 9, limit, target)
    assert (plan and plan.ids) == ids


def test_average_hides_delay():
    """平均で組むと間に合って見えるが、遵守確率は80%であることを確かめる。"""
    plan = average_plan(SMALL, 0, 9, 100)
    assert plan.ids == ("A1", "B1")
    assert plan.on_time == pytest.approx(0.8)


@pytest.mark.parametrize("target", [0, 0.8, 0.95, 0.99])
@pytest.mark.parametrize("due", [24, 35])
def test_enumeration(target, due):
    """実データの最小費用を、全2,496通りの列挙と照合する。

    Parameters
    ----------
    target : float
        目標の遵守確率。
    due : int
        納期の日。
    """
    services = read_services()
    plan = solve(services, 0, due, 8000, target)
    expected = enumerate_best(services, 0, due, 8000, target)
    assert (plan and plan.cost_yen) == expected


def test_plan_is_consistent():
    """報告する費用・排出量・遵守確率が、手配の列からの検算と一致する。"""
    services = read_services()
    plan = solve(services)
    checked, rows = evaluate(services, plan.ids)
    assert (checked.cost_yen, checked.co2_kg) == (plan.cost_yen, plan.co2_kg)
    assert checked.on_time == pytest.approx(plan.on_time)
    assert sum(rows[-1]["arrivals"].values()) == pytest.approx(1)


def test_diagnose():
    """原因の分類と、緩和量が最小であることを確かめる。"""
    services = read_services()
    assert diagnose(services).status == "手配可能"
    assert diagnose([s for s in services if s.to_state != "T"]).status == "接続なし"
    assert diagnose(services, co2_limit=100).status == "排出枠不足"
    assert diagnose(services, due_day=5).status == "納期不足"
    assert diagnose(services, due_day=5, co2_limit=100).status == "両方不足"

    found = diagnose(services, due_day=26, co2_limit=4000)
    assert found.status == "組合せ不可"
    assert solve(services, 0, 26 + found.extra_days, 4000)
    assert not solve(services, 0, 26 + found.extra_days - 1, 4000)
    assert solve(services, 0, 26, 4000 + found.extra_co2_kg)
    assert not solve(services, 0, 26, 4000 + found.extra_co2_kg - 1)
    assert solve(services, 0, 26, 4000, found.best_on_time)


def test_invalid_input(tmp_path):
    """範囲外の条件と、実績の欠けた入力を拒むことを確かめる。

    Parameters
    ----------
    tmp_path : Path
        一時フォルダ。
    """
    with pytest.raises(ValueError, match="目標"):
        solve(SMALL, target=1.1)
    assert solve(SMALL, start_day=9, due_day=8) is None
    header = "id,from_state,to_state,operation,cost_yen,co2_kg,interval_day,first_day\n"
    table, history = tmp_path / "s.csv", tmp_path / "r.csv"
    table.write_text(header + "L1,S,T,船,1,1,0,0\n", encoding="utf-8")
    history.write_text("service_id,number,days\n", encoding="utf-8")
    with pytest.raises(ValueError, match="実績がありません"):
        read_services(table, history)


def test_evaluation_inputs():
    """検証用の条件が再現でき、変更が狙いどおり反映されることを確かめる。"""
    assert make_scenarios(5) == make_scenarios(5)
    services = read_services()
    assert not any(s.to_state == "P1_in" for s in available(services, ["P1"]))
    assert all(len(s.durations) == 1 for s in stretch(services, 0))
    assert [s.durations for s in stretch(services, 1)] == [
        tuple((d, pytest.approx(p)) for d, p in s.durations) for s in services
    ]


def test_scaled_services():
    """測定用のデータでも、全列挙と費用が一致することを確かめる。"""
    services = scaled_services(2, 2)
    plans = search(services, 0, 64, 9000, 0.95)
    assert min(p.cost_yen for p in plans) == enumerate_best(services, 0, 64, 9000, 0.95)


def test_dominated_choice_is_ignored():
    """高くて遅い手配を加えても、最適案が変わらないことを確かめる。"""
    worse = replace(SMALL[1], id="A3", cost_yen=16, durations=((2, 1.0),))
    assert solve([*SMALL, worse], 0, 9, 100, 0.95).ids == ("A2", "B1")
