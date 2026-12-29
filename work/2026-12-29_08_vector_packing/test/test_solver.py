"""積み合わせの求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import product

import pytest

from src.diagnose import diagnose, extra_vehicles
from src.evaluate import TROUBLES, random_items
from src.plot_case import SMALL
from src.report import plan_rows
from src.solver import (
    SYMMETRY,
    Data,
    Item,
    Vehicle,
    audit,
    by_hand,
    check,
    fits,
    read_data,
    solve,
    tenths,
)


def small(count=3):
    """問題設定の小例。4t車だけで、重さ2,700kg、体積26m³まで。"""
    items = tuple(Item(name, (weight, 10 * volume, 0)) for name, weight, volume in SMALL)
    return Data(items, (Vehicle("4t車", (2700, 260, 10), 36000, count),))


def every(data):
    """荷物ごとに載せる車（か積み残し）をすべて試し、(積み残し, 費用) の最小を返す。"""
    fleet, best = data.fleet(), None
    for places in product(range(-1, len(fleet)), repeat=len(data.items)):
        groups = [[i for i, p in enumerate(places) if p == j] for j in range(len(fleet))]
        if all(fits(data, v, chosen) for v, chosen in zip(fleet, groups, strict=True)):
            cost = sum(v.cost for v, chosen in zip(fleet, groups, strict=True) if chosen)
            value = (places.count(-1), cost)
            best = min(best or value, value)
    return best


def random_case(seed):
    """荷物5件、車3台か4台の小さな例。上限をきつくして、積み残しも起こす。"""
    rng = random.Random(seed)
    vehicles = (
        Vehicle("大", (rng.randrange(1500, 4001, 100), rng.randint(120, 250), 6), 30, 1),
        Vehicle("小", (rng.randrange(900, 2001, 100), rng.randint(60, 150), 4), 20, 2),
    )
    return Data(random_items(rng, 5), vehicles, rng.choice((80, 100)))


def test_small_example():
    """飲料・ふとん・工具と、ねじ・食器に分けると2台。1台では足りない。"""
    data = small()
    found = solve(data)
    assert found.cost == 72000
    assert {chosen for _, chosen in found.loads} == {(0, 1, 4), (2, 3)}
    assert solve(small(1)).status == "実行不能"
    # 飲料・食器と、ふとん・ねじに分けると、工具がどちらにも載らない。
    car = data.vehicles[0]
    assert fits(data, car, (0, 3)) and fits(data, car, (1, 2))
    assert not fits(data, car, (0, 3, 4)) and not fits(data, car, (1, 2, 4))


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """積み残しの件数と費用が、全列挙と一致する。対称性の減らし方によらない。"""
    data = random_case(seed)
    left, cost = every(data)
    for symmetry in SYMMETRY:
        found = solve(data, leave=True, symmetry=symmetry)
        assert (found.status, len(found.left), found.cost) == ("最適", left, cost)
        assert not audit(data, found.loads, found.left)
        strict = solve(data, symmetry=symmetry)
        assert strict.cost == cost if left == 0 else strict.status == "実行不能"


def test_kinds_are_never_added_together():
    """重さと体積は別々に見る。片方に余裕があっても、もう片方が超えたら載らない。"""
    car = Vehicle("4t車", (2700, 266, 10), 36000, 1)
    data = Data((Item("鉄", (2700, 10, 1)), Item("綿", (0, 256, 0))), (car,))
    assert fits(data, car, (0, 1))
    heavier = replace(data, items=(Item("鉄", (2701, 10, 1)), data.items[1]))
    bigger = replace(data, items=(data.items[0], Item("綿", (0, 257, 0))))
    more = replace(data, items=(Item("鉄", (2700, 10, 11)), data.items[1]))
    assert solve(data).status == "最適"
    for case in (heavier, bigger, more):
        assert solve(case).status == "実行不能"


def test_exact_volume_limit_has_no_rounding_error():
    """0.1m³の荷物3個が、0.3m³の上限ちょうどに載る（小数で足すと0.3を超える）。"""
    assert 0.1 + 0.1 + 0.1 > 0.3
    car = Vehicle("小", (10, tenths("0.3"), 1), 1, 1)
    data = Data(tuple(Item(str(k), (1, tenths("0.1"), 0)) for k in range(3)), (car,))
    assert solve(data).status == "最適"


def test_fill_applies_only_to_volume():
    """使える割合は体積だけに掛かり、0.1m³単位で切り捨てる。"""
    data = read_data()
    assert [data.limit(v) for v in data.vehicles] == [
        (13200, 476, 16),
        (2700, 266, 10),
        (2000, 149, 4),
    ]


@pytest.mark.parametrize("name", list(TROUBLES))
def test_extra_vehicles_are_minimal(name):
    """追加の台数で全部を積め、1台少ないと積めない。"""
    data = TROUBLES[name](read_data())
    assert diagnose(data).status == "積み切れない"
    for vehicle in data.vehicles:
        need = extra_vehicles(data, vehicle.name)
        for count, status in ((need, "最適"), ((need or 0) - 1, "実行不能")):
            if need is None or count < 0:
                continue
            more = tuple(
                replace(v, count=v.count + count) if v.name == vehicle.name else v
                for v in data.vehicles
            )
            assert solve(replace(data, vehicles=more)).status == status


def test_diagnosis_names_the_cause():
    """1つでも載らない荷物、合計の不足、組合せの悪さを区別する。"""
    texts = [" ".join(diagnose(change(read_data())).causes) for change in TROUBLES.values()]
    assert "重さの合計" in texts[0] and "組合せ" in texts[1]
    assert "体積の合計" in texts[2] and "大型機械" in texts[3]


def test_no_vehicles():
    """車が1台もなければ、全部を積み残す。"""
    data = small(0)
    assert solve(data).status == "実行不能"
    assert solve(data, leave=True).left == (0, 1, 2, 3, 4)


def test_base_case():
    """基本条件の解が要望を守り、今のやり方より安い。明細に全部の荷物がある。"""
    data = read_data()
    found, (loads, left) = solve(data), by_hand(data)
    assert (found.status, found.cost) == ("最適", 157000)
    assert not audit(data, found.loads) and not audit(data, loads, left)
    assert sum(v.cost for v, _ in loads) == 219000 and not left
    assert sorted(plan_rows(data, found.loads)["item"]) == sorted(i.name for i in data.items)
    # 重さだけを見ると安く見えるが、体積とパレットの上限を超える。
    light = solve(data, kinds=(0,))
    assert light.cost == 121000 and audit(data, light.loads)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, items=()),
        lambda d: replace(d, items=(d.items[0], d.items[0])),
        lambda d: replace(d, items=(Item("負", (-1, 0, 0)),)),
        lambda d: replace(d, items=(Item("種類が足りない", (1, 1)),)),
        lambda d: replace(d, vehicles=(replace(d.vehicles[0], limits=(0, 1, 1)),)),
        lambda d: replace(d, fill=0),
        lambda d: replace(d, fill=101),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))


def test_too_fine_volume_is_rejected():
    """0.1m³より細かい体積は、黙って丸めずに知らせる。"""
    with pytest.raises(ValueError):
        tenths("1.25")
