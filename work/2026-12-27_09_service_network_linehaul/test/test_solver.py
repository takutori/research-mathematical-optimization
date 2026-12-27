"""行き先表とトラックの台数を、小例の全列挙と独立な検算で確かめる。"""

import itertools
import random
import shutil
from dataclasses import replace

import numpy as np
import pytest

from src.diagnose import diagnose
from src.evaluate import large, scaled
from src.rule import current_rule
from src.solver import RELAX, ROOT, Data, audit, read_data, solve

ARCS = list(itertools.permutations("甲乙丙", 2))
# 3拠点・6区間に、余分に足す台数の組をすべて並べたもの。
EXTRA = np.array(list(itertools.product(range(4), repeat=6)))


def small(trucks=9, capacity=9):
    """3拠点で、甲→乙と甲→丙に8個ずつ、乙→甲に16個ある小例を作る。1台に16個積める。"""
    lanes = {
        ("甲", "乙"): 100,
        ("乙", "甲"): 100,
        ("甲", "丙"): 100,
        ("丙", "甲"): 100,
        ("乙", "丙"): 30,
        ("丙", "乙"): 30,
    }
    demand = {("甲", "乙"): 8, ("甲", "丙"): 8, ("乙", "甲"): 16}
    nodes = "甲乙丙"
    return Data(lanes, demand, 16, 1, trucks, 1, dict.fromkeys(nodes, capacity), dict.fromkeys(nodes, "乙"))


def random_case(seed):
    """3拠点の、全列挙できる入力を乱数で作る。"""
    rng = random.Random(seed)
    lanes = {a: rng.randint(10, 90) for a in ARCS}
    demand = {a: rng.randint(0, 5) for a in ARCS}
    capacity = {n: rng.randint(0, 5) for n in "甲乙丙"}
    return Data(
        lanes,
        demand,
        rng.randint(3, 6),
        rng.randint(0, 5),
        rng.randint(3, 9),
        rng.randint(0, 1),
        capacity,
        dict.fromkeys("甲乙丙", "乙"),
    )


def plans(data):
    """行き先表をすべて試し、(費用の配列, 台数の配列, 能力の超過) を順に返す。"""
    costs = np.array([data.lanes[a] for a in ARCS])
    ways = []
    for d in "甲乙丙":
        a, b = (n for n in "甲乙丙" if n != d)
        ways.append([{(a, d): d, (b, d): d}, {(a, d): b, (b, d): d}, {(a, d): d, (b, d): a}])
    for parts in itertools.product(*ways):
        table = parts[0] | parts[1] | parts[2]
        load, moved = dict.fromkeys(ARCS, 0), dict.fromkeys("甲乙丙", 0)
        used = 0
        for (o, d), v in data.demand.items():
            j = table[o, d]
            load[o, j] += v
            if j != d and v:
                load[j, d] += v
                moved[j] += v
                used = 1
        if used > data.transfers:
            continue
        trucks = EXTRA + np.array([-(-load[a] // data.size) for a in ARCS])
        even = np.ones(len(trucks), bool)
        for n in "甲乙丙":
            sign = np.array([(i == n) - (j == n) for i, j in ARCS])
            even &= trucks @ sign == 0
        trucks = trucks[even]
        over = sum(max(0, moved[n] - data.capacity[n]) for n in moved)
        yield trucks @ costs + data.handling * sum(moved.values()), trucks.sum(axis=1), over


def enumerate_best(data):
    """上限を守る計画の最小費用を、全列挙で求める。"""
    found = [
        cost[count <= data.trucks].min()
        for cost, count, over in plans(data)
        if not over and (count <= data.trucks).any()
    ]
    return int(min(found)) if found else None


def test_small_case():
    """三角に回る手計算と一致する。"""
    found = solve(small())
    assert (found.status, found.cost_yen) == ("最適", 238)
    assert found.trucks == {("甲", "丙"): 1, ("丙", "乙"): 1, ("乙", "甲"): 1}
    assert found.table["甲", "乙"] == "丙"


@pytest.mark.parametrize("seed", range(80))
def test_enumeration(seed):
    """全列挙の最小費用、または実行不能と一致し、台数の下限の式の有無で変わらない。"""
    data = random_case(seed)
    found, best = solve(data), enumerate_best(data)
    assert found.cost_yen == best
    assert found.status == ("実行不能" if best is None else "最適")
    assert solve(data, strong=False).cost_yen == best


@pytest.mark.parametrize("seed", range(8))
def test_audit_on_random_changes(seed):
    """条件を変えても、提案が独立の検算に合格し、現行ルールより高くならない。"""
    data = scaled(read_data(), 0.8, random.Random(seed))
    found = solve(data)
    checked = audit(data, found.table, found.trucks)
    assert not checked["problems"] and len(checked["paths"]) == len(data.demand)
    assert checked["cost_yen"] == found.cost_yen
    for strong in (True, False):
        assert solve(data, linear=True, strong=strong).cost_yen <= found.cost_yen + 1e-6
    ruled = audit(data, *current_rule(data))
    assert ruled["problems"] or found.cost_yen <= ruled["cost_yen"]


def test_exact_limits():
    """上限がちょうど足りれば解け、1つ減らすと実行不能になる。"""
    assert solve(small(trucks=3, capacity=8)).status == "最適"
    assert solve(small(trucks=2, capacity=8)).status == "実行不能"
    assert solve(small(trucks=3, capacity=7)).status == "実行不能"
    assert solve(small(trucks=4, capacity=0)).status == "最適"


@pytest.mark.parametrize("seed", range(80))
def test_least_relaxation(seed):
    """緩める量の最小値が、全列挙と一致する。"""
    data = random_case(seed)
    if solve(data).status == "最適":
        return
    options = [(max(0, int(count.min()) - data.trucks), over) for _, count, over in plans(data)]
    amounts = (
        [more for more, over in options if not over],
        [over for more, over in options if not more],
        [more + over for more, over in options],
    )
    for name, values in zip(RELAX, amounts, strict=False):
        need = solve(data, name)
        assert need.status == ("最適" if values else "実行不能")
        if values:
            assert sum(need.extra.values()) == min(values)
    need = solve(data, RELAX[3])
    assert need.status == "最適"
    rest = replace(data, demand={k: v - need.left.get(k, 0) for k, v in data.demand.items()})
    assert enumerate_best(rest) == need.cost_yen
    amount = sum(need.extra.values())
    if amount <= 4:
        for cut in itertools.product(*(range(v + 1) for v in data.demand.values())):
            if sum(cut) == amount - 1:
                less = {k: v - c for (k, v), c in zip(data.demand.items(), cut, strict=True)}
                assert enumerate_best(replace(data, demand=less)) is None


def test_large_case_is_usable():
    """規模の検証用の入力は、どの組も届き、小さければ最適まで解ける。"""
    data = large(5, random.Random(1))
    found = solve(data)
    assert found.status == "最適"
    assert not audit(data, found.table, found.trucks)["problems"]


def test_message():
    """台数の不足と、届かない組を、原因として文にする。"""
    text = diagnose(scaled(read_data(), 1.2)).message()
    assert "使えるのは38台" in text and "トラックを増やす" in text
    text = diagnose(replace(read_data(), transfers=1)).message()
    assert "回数の上限では届かない荷物があります" in text and "仙台→福岡" in text


def test_audit_finds_problems():
    """循環する行き先表、台数の偏り、積み残しを見つける。"""
    data = small()
    loop = {("甲", "乙"): "丙", ("丙", "乙"): "甲", ("甲", "丙"): "丙", ("乙", "甲"): "甲"}
    problems = " ".join(audit(data, loop, {("甲", "丙"): 1})["problems"])
    assert "甲→乙: 届かない" in problems
    assert "出る台数と着く台数が違う" in problems
    assert "乙→甲: 積み切れない" in problems


@pytest.mark.parametrize(
    "change",
    [
        {"demand": {}},
        {"lanes": {}},
        {"demand": {("甲", "乙"): -1}},
        {"demand": {("甲", "丁"): 1}},
        {"demand": {("甲", "甲"): 1}},
        {"hub": {"甲": "乙"}},
        {"size": 0},
        {"trucks": -1},
        {"transfers": -1},
    ],
)
def test_bad_input(change):
    """不備のある入力を拒む。"""
    with pytest.raises(ValueError):
        solve(replace(small(), **change))


@pytest.mark.parametrize("change", ["欠損", "小数", "重複"])
def test_bad_file(tmp_path, change):
    """欠損、整数でない値、重複のあるファイルを拒む。"""
    for name in ("lanes.csv", "demand.csv", "settings.json"):
        shutil.copy(ROOT / name, tmp_path)
    path = tmp_path / "demand.csv"
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    head = lines[1].rsplit(",", 1)[0]
    lines[1] = {"欠損": f"{head},", "小数": f"{head},1.5", "重複": lines[2]}[change]
    path.write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_repeatable():
    """続けて解いても、前の結果が混ざらない。"""
    data = read_data()
    before = solve(data).cost_yen
    solve(scaled(data, 0.8))
    assert solve(data).cost_yen == before
