"""求解、検算、現行ルール、原因の診断を確かめる。"""

import random
import shutil
from dataclasses import replace

import networkx as nx
import pytest

from src.diagnose import RELAX, diagnose, find_cause, least
from src.rule import current_rule
from src.solver import (
    ROOT,
    Arc,
    Data,
    audit,
    build_network,
    check,
    min_cost_flow,
    read_data,
    solve,
)


def small(**changes):
    """手計算できる、工場・倉庫・地域が一つずつの3週間の例を作る。"""
    data = Data(
        weeks=("a", "b", "c"),
        regular_kyen={"工場": 0},
        overtime_kyen={"工場": 30},
        regular={("工場", t): 5 for t in (1, 2, 3)},
        overtime={("工場", t): 2 for t in (1, 2, 3)},
        minimum={("工場", t): 0 for t in (1, 2, 3)},
        lanes={("工場", "倉庫"): (10, 20, 0), ("倉庫", "地域"): (5, 20, 0)},
        warehouses={
            "倉庫": {
                "own_lots": 3,
                "own_kyen": 2,
                "outside_lots": 3,
                "outside_kyen": 5,
                "initial_lots": 0,
                "arriving_lots": 0,
                "safety_lots": 0,
                "final_lots": 0,
            }
        },
        demand={("地域", 1): 3, ("地域", 2): 4, ("地域", 3): 9},
    )
    return replace(data, **changes)


def house(**changes):
    """小例の倉庫の一部の値を変える。"""
    return {"倉庫": {**small().warehouses["倉庫"], **changes}}


def draw(seed):
    """照合用に、小さな入力を乱数で作る。"""
    rng = random.Random(seed)
    weeks, plants, houses, regions = 4, ("P", "Q"), ("U", "V"), ("X", "Y")
    keys = [(p, t) for p in plants for t in range(1, weeks + 1)]
    regular = {k: rng.randint(2, 8) for k in keys}
    lanes = {(p, h): (rng.randint(1, 9), rng.randint(3, 9), rng.randint(0, 1)) for p in plants for h in houses}
    lanes |= {(h, r): (rng.randint(1, 9), rng.randint(2, 9), 0) for h in houses for r in regions}
    warehouses = {}
    for h in houses:
        own = rng.randint(1, 6)
        warehouses[h] = {
            "own_lots": own,
            "own_kyen": rng.randint(1, 3),
            "outside_lots": rng.randint(0, 3),
            "outside_kyen": rng.randint(3, 6),
            "initial_lots": rng.randint(0, 6),
            "arriving_lots": rng.randint(0, 2),
            "safety_lots": rng.randint(0, min(2, own)),
            "final_lots": rng.randint(0, min(3, own)),
        }
    return Data(
        weeks=tuple("abcd"),
        regular_kyen={"P": 0, "Q": rng.randint(0, 5)},
        overtime_kyen={"P": rng.randint(3, 9), "Q": rng.randint(6, 12)},
        regular=regular,
        overtime={k: rng.randint(0, 3) for k in keys},
        minimum={k: rng.randint(0, regular[k] // 2) for k in keys},
        lanes=lanes,
        warehouses=warehouses,
        demand={(r, t): rng.randint(1, 8) for r in regions for t in range(1, weeks + 1)},
    )


def other_solver(arcs, need):
    """下限を取り除く変換をして、networkx のネットワーク単体法で解く。"""
    graph = nx.MultiDiGraph()
    left = dict(need)
    for a in arcs:
        left[a.head] -= a.lower
        left[a.tail] += a.lower
    for node, lots in left.items():
        graph.add_node(node, demand=lots)
    for a in arcs:
        graph.add_edge(a.tail, a.head, capacity=a.upper - a.lower, weight=a.cost)
    try:
        cost, _ = nx.network_simplex(graph)
    except nx.NetworkXUnfeasible:
        return None
    return cost + sum(a.lower * a.cost for a in arcs)


def test_small_example():
    """小例の最小費用は、手計算の280千円になる。"""
    data = small()
    found, arcs = solve(data)
    result = audit(data, arcs, found.flow)
    assert (found.status, found.cost_kyen) == ("最適", 280)
    assert (result["cost_kyen"], result["problems"]) == (280, [])
    assert result["stock"] == {("倉庫", 1): 2, ("倉庫", 2): 3, ("倉庫", 3): 0}


def test_base_case():
    """基本条件の計画は、検算に合格し、networkx の最適値と一致する。"""
    data = read_data()
    found, arcs = solve(data)
    result = audit(data, arcs, found.flow)
    assert result["problems"] == [] and result["cost_kyen"] == found.cost_kyen
    assert other_solver(*build_network(data)) == found.cost_kyen


@pytest.mark.parametrize("seed", range(60))
def test_random_cases(seed):
    """乱数の入力で、最適値と実行不能の判定が networkx と一致する。"""
    data = draw(seed)
    found, arcs = solve(data)
    expected = other_solver(*build_network(data))
    assert found.cost_kyen == expected
    assert (found.status == "実行不能") == (expected is None)
    if expected is not None:
        assert audit(data, arcs, found.flow)["problems"] == []


def test_random_cases_cover_both():
    """照合に使う入力は、解けるものと実行不能なものを両方含む。"""
    statuses = {solve(draw(seed))[0].status for seed in range(60)}
    assert statuses == {"最適", "実行不能"}


@pytest.mark.parametrize("seed", range(30))
def test_rule_never_beats_optimum(seed):
    """現行ルールが全部届けたときは検算に合格し、最適値を下回らない。"""
    data = draw(seed)
    flow, missing = current_rule(data)
    found, arcs = solve(data)
    result = audit(data, arcs, flow)
    if missing:
        assert result["problems"]
    else:
        assert not [p for p in result["problems"] if "需要" in p or "必要" in p]
        if not result["problems"]:
            assert result["cost_kyen"] >= found.cost_kyen


def test_saving_bounds_real_change():
    """上限を1変えたときの費用は、双対変数が示す範囲に収まる。"""
    data = read_data()
    arcs, need = build_network(data)
    found = min_cost_flow(arcs, need)
    marked = [e for e, s in enumerate(found.saving) if s > 0]
    assert marked
    for e in marked[::8]:
        more, less = list(arcs), list(arcs)
        more[e] = replace(arcs[e], upper=arcs[e].upper + 1)
        less[e] = replace(arcs[e], upper=arcs[e].upper - 1)
        assert found.cost_kyen - min_cost_flow(more, need).cost_kyen <= found.saving[e] + 1e-6
        worse = min_cost_flow(less, need).cost_kyen
        assert worse is None or worse - found.cost_kyen >= found.saving[e] - 1e-6


def test_exact_capacity_and_one_less():
    """能力がちょうど足りれば解け、需要が1増えると実行不能になる。"""
    # 3週で作れるのは21。倉庫に入るのは6なので、3週目に届くのは最大で13。
    demand = {("地域", 1): 3, ("地域", 2): 4, ("地域", 3): 13}
    assert solve(small(demand=demand))[0].status == "最適"
    data = small(demand={**demand, ("地域", 3): 14})
    assert solve(data)[0].status == "実行不能"
    result = diagnose(data)
    assert result.cause.lots == 1 and result.surplus == 0
    assert result.need["残業を増やす"].lots == 1
    assert result.need["外部倉庫を広げる"].lots == 1
    assert result.need["出荷を断る"].lots == 1
    assert result.need["納期を遅らせる"].lots is None
    assert "1ロット足りません" in result.message()


def test_late_delivery_option():
    """山が途中の週にあれば、納期を遅らせる案が見つかる。"""
    data = small(demand={("地域", 1): 9, ("地域", 2): 1, ("地域", 3): 1})
    need = diagnose(data).need["納期を遅らせる"]
    assert (need.lots, need.where) == (2, (("地域", 1, 2),))


def test_surplus():
    """初期在庫が多すぎて入らないときは、余りとして示す。"""
    data = small(
        demand={("地域", t): 0 for t in (1, 2, 3)}, warehouses=house(initial_lots=10)
    )
    cause, surplus = find_cause(data)
    assert (cause.lots, surplus) == (0, 4)
    assert "行き場がありません" in diagnose(data).message()


@pytest.mark.parametrize("seed", range(60))
def test_diagnosis(seed):
    """不足の証拠が成り立ち、緩和量は別の解法で求めた最小値と一致する。"""
    data = draw(seed)
    if solve(data)[0].status == "最適":
        return
    cause, surplus = find_cause(data)
    assert cause.lots or surplus
    if cause.lots and not surplus:
        assert cause.needed - cause.available == cause.lots
    arcs, need = build_network(data)
    free = -need["供給元"]
    for name, (kinds, way, _) in RELAX.items():
        found = least(data, name)
        plain, moved = [], 0
        for a in arcs:
            if way == "下限" and a.kind in kinds:
                moved += a.lower
                plain.append(replace(a, lower=0, upper=a.lower, cost=-1))
                plain.append(replace(a, lower=0, upper=a.upper - a.lower, cost=0))
            else:
                plain.append(replace(a, cost=0))
                if a.kind in kinds:
                    plain.append(replace(a, lower=0, upper=free, cost=1))
        for r, t in data.demand:
            if way == "欠品":
                plain.append(Arc("供給元", (r, t), 0, free, 1, "", "", t))
            if way == "納期" and (r, t + 1) in data.demand:
                plain.append(Arc((r, t + 1), (r, t), 0, free, 1, "", "", t))
        expected = other_solver(plain, need)
        assert found.lots == (None if expected is None else expected + moved)
        if found.lots is not None:
            assert sum(x for *_, x in found.where) == found.lots


def test_relaxed_overtime_is_enough():
    """返された週と量だけ残業を増やすと、示された費用で計画が立つ。"""
    data = read_data()
    data = replace(data, demand={k: round(v * 1.1) for k, v in data.demand.items()})
    need = least(data, "残業を増やす")
    overtime = dict(data.overtime)
    for plant, week, lots in need.where:
        overtime[plant, week] += lots
    found, _ = solve(replace(data, overtime=overtime))
    assert (found.status, found.cost_kyen) == ("最適", need.cost_kyen)


def test_minimum_above_regular():
    """最低生産が通常生産を超えるときは、残業で満たす。"""
    data = small(
        minimum={("工場", 1): 6, ("工場", 2): 0, ("工場", 3): 0},
    )
    found, arcs = solve(data)
    assert audit(data, arcs, found.flow)["problems"] == []
    made = [x for a, x in zip(arcs, found.flow, strict=True) if a.week == 1 and "生産" in a.kind]
    assert sum(made) >= 6


@pytest.mark.parametrize(
    "changes",
    [
        {"demand": {("地域", 1): -1, ("地域", 2): 0, ("地域", 3): 0}},
        {"demand": {("地域", 1): 1}},
        {"demand": {("地域", 1): 1.5, ("地域", 2): 0, ("地域", 3): 0}},
        {"lanes": {("地域", "工場"): (1, 1, 0)}},
        {"lanes": {("工場", "倉庫"): (1, 1, 2)}},
        {"minimum": {("工場", 1): 8, ("工場", 2): 0, ("工場", 3): 0}},
        {"warehouses": house(safety_lots=4)},
        {"regular_kyen": {"工場": 31}},
    ],
)
def test_bad_input(changes):
    """入力の不備は、求解の前に断る。"""
    with pytest.raises(ValueError):
        check(small(**changes))


def test_bad_file(tmp_path):
    """数字でない値や重複した行は、読み込みで断る。"""
    names = ["production.csv", "lanes.csv", "warehouses.csv", "demand.csv", "settings.json"]
    for name in names:
        shutil.copy(ROOT / name, tmp_path / name)
    path = tmp_path / "demand.csv"
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(text + text.splitlines()[1] + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="重複"):
        read_data(tmp_path)
    path.write_text(text.replace("北日本,1,5", "北日本,1,五"), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_repeat_gives_same_cost():
    """条件を変えて解いた後も、元の条件の結果は変わらない。"""
    first = solve(small())[0].cost_kyen
    solve(small(warehouses=house(own_lots=0, outside_lots=0)))
    assert solve(small())[0].cost_kyen == first
