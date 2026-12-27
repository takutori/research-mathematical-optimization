"""鉄道とトラックへの割り当てを、小例の全列挙と独立な検算で確かめる。"""

import itertools
import random
import shutil
from dataclasses import replace

import pytest

from src.diagnose import diagnose
from src.evaluate import scaled
from src.rule import current_rule
from src.solver import RELAX, ROOT, WAGON, Data, audit, read_data, solve

SIZE = {"12ft": 2, "31ft": 5}
LOAD = {"12ft": 2, "31ft": 1}


def small(trucks=5, slots=5, boxes=(2, 1)):
    """甲→乙→丙の路線に、甲→丙の2種類の荷物がある小例を作る。"""
    return Data(
        rail={("甲", "乙"): (100, slots), ("乙", "丙"): (100, slots)},
        shipments={
            "A": ("甲", "丙", "12ft", boxes[0], 3000),
            "B": ("甲", "丙", "31ft", boxes[1], 3000),
        },
        slots=SIZE,
        per_truck=LOAD,
        trucks=trucks,
    )


def random_case(seed):
    """3駅・3品種の、全列挙できる入力を乱数で作る。"""
    rng = random.Random(seed)
    names = "甲乙丙"
    rail = {a: (rng.randint(50, 300), rng.randint(0, 9)) for a in itertools.permutations(names, 2)}
    shipments = {
        k: (*rng.sample(names, 2), rng.choice(["12ft", "31ft"]), rng.randint(1, 3), rng.randint(800, 3000))
        for k in "ABC"
    }
    return Data(rail, shipments, SIZE, LOAD, rng.randint(0, 3))


def enumerate_best(data):
    """1個ずつの運び方（直行、経由、トラック）を全列挙し、最小費用を求める。"""
    ways = []
    for k, (origin, destination, _, boxes, _) in data.shipments.items():
        middle = next(n for n in "甲乙丙" if n not in (origin, destination))
        paths = [((origin, destination),), ((origin, middle), (middle, destination)), None]
        ways.append([(k, c) for c in itertools.combinations_with_replacement(paths, boxes)])
    best = None
    for plan in itertools.product(*ways):
        rail, truck = {}, {}
        for k, paths in plan:
            for path in paths:
                for a in path or ():
                    rail[k, a] = rail.get((k, a), 0) + 1
            count = paths.count(None)
            if count:
                truck[k] = (count, -(-count // data.per_truck[data.shipments[k][2]]))
        checked = audit(data, rail, truck)
        if not checked["problems"] and (best is None or checked["cost_yen"] < best):
            best = checked["cost_yen"]
    return best


def test_small_case():
    """12ftの2個を鉄道、31ftをトラックに載せる手計算と一致する。"""
    found = solve(small())
    assert (found.status, found.cost_yen) == ("最適", 3800)
    assert found.rail == {("A", ("甲", "乙")): 2, ("A", ("乙", "丙")): 2}
    assert found.truck == {"B": (1, 1)}


def test_linear_relaxation_is_fractional():
    """整数の条件を外すと、31ftの0.2個を鉄道に載せる答えが出る。"""
    loose = solve(small(), linear=True)
    assert loose.cost_yen == pytest.approx(3400)
    assert loose.rail["B", ("甲", "乙")] == pytest.approx(0.2)


@pytest.mark.parametrize("seed", range(40))
def test_enumeration(seed):
    """全列挙の最小費用、または実行不能と一致する。"""
    data = random_case(seed)
    found, best = solve(data), enumerate_best(data)
    assert found.cost_yen == best
    assert found.status == ("実行不能" if best is None else "最適")


@pytest.mark.parametrize("seed", range(12))
def test_audit_on_random_changes(seed):
    """条件を変えても、提案が独立の検算に合格し、現行ルールより高くならない。"""
    data = scaled(read_data(), 0.9, 40, rng=random.Random(seed))
    found = solve(data)
    checked = audit(data, found.rail, found.truck)
    assert not checked["problems"] and not checked["missing"]
    assert checked["cost_yen"] == found.cost_yen
    rail, truck, missing = current_rule(data)
    ruled = audit(data, rail, truck)
    assert not ruled["problems"]
    assert missing or found.cost_yen <= ruled["cost_yen"]


def test_exact_capacity():
    """枠とトラックがちょうど足りれば解け、1つ減らすと実行不能になる。"""
    assert solve(small(trucks=1)).status == "最適"
    assert solve(small(trucks=0)).status == "実行不能"
    assert solve(small(trucks=0, slots=9)).status == "最適"
    assert solve(small(trucks=0, slots=8)).status == "実行不能"


@pytest.mark.parametrize("name", RELAX)
@pytest.mark.parametrize("level", [1.1, 1.2])
def test_least_relaxation(name, level):
    """返された量で計画が立ち、合計を1減らすと計画が立たない。"""
    data = scaled(read_data(), level)
    assert solve(data).status == "実行不能"
    need = solve(data, name)
    amount = sum(need.extra.values())
    assert need.status == "最適" and amount > 0
    if name == "鉄道の枠を増やす":
        rail = {a: (c, s + WAGON * need.extra.get(a, 0)) for a, (c, s) in data.rail.items()}
        assert solve(replace(data, rail=rail)).status == "最適"
    elif name == "トラックを増やす":
        assert solve(replace(data, trucks=data.trucks + amount)).status == "最適"
        assert solve(replace(data, trucks=data.trucks + amount - 1)).status == "実行不能"
    else:
        ships = {k: (*v[:3], v[3] - need.extra.get(k, 0), v[4]) for k, v in data.shipments.items()}
        assert solve(replace(data, shipments=ships)).status == "最適"


@pytest.mark.parametrize("seed", range(40))
def test_least_decline_by_enumeration(seed):
    """見送る個数の最小値が、減らし方の全列挙と一致する。"""
    data = random_case(seed)
    if solve(data).status == "最適":
        return
    counts = [v[3] for v in data.shipments.values()]
    best = min(
        sum(cut)
        for cut in itertools.product(*(range(c + 1) for c in counts))
        if enumerate_best(
            replace(
                data,
                shipments={
                    k: (*v[:3], v[3] - c, v[4])
                    for (k, v), c in zip(data.shipments.items(), cut, strict=True)
                },
            )
        )
        is not None
    )
    assert sum(solve(data, "出荷を見送る").extra.values()) == best


def test_message():
    """原因、必要な量、解決しない対応を文にする。"""
    text = diagnose(scaled(read_data(), 1.1)).message()
    assert "トラックが28台要ります" in text and "鉄道の枠を増やす: 3両" in text


@pytest.mark.parametrize(
    "change",
    [
        {"shipments": {"A": ("甲", "甲", "12ft", 1, 1)}},
        {"shipments": {"A": ("甲", "丁", "12ft", 1, 1)}},
        {"shipments": {"A": ("甲", "丙", "20ft", 1, 1)}},
        {"shipments": {"A": ("甲", "丙", "12ft", -1, 1)}},
        {"shipments": {}},
        {"rail": {("甲", "丙"): (1, -1)}},
        {"trucks": -1},
    ],
)
def test_bad_input(change):
    """不備のある入力を拒む。"""
    with pytest.raises(ValueError):
        solve(replace(small(), **change))


@pytest.mark.parametrize(("old", "new"), [("12ft,6", "12ft,"), ("12ft,6", "12ft,1.5"), ("S02", "S01")])
def test_bad_file(tmp_path, old, new):
    """欠損、整数でない値、重複のあるファイルを拒む。"""
    for name in ("rail.csv", "shipments.csv", "settings.json"):
        shutil.copy(ROOT / name, tmp_path)
    path = tmp_path / "shipments.csv"
    path.write_text(path.read_text(encoding="utf-8-sig").replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_repeatable():
    """続けて解いても、前の結果が混ざらない。"""
    data = read_data()
    before = solve(data).cost_yen
    solve(scaled(data, 0.8))
    assert solve(data).cost_yen == before
