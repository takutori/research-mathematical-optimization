"""発注の間隔と届く週を、手計算、全列挙、モデルを使わない検算で確かめる。"""

import math
import random
import shutil
from dataclasses import replace
from itertools import product

import pytest

from src.diagnose import diagnose
from src.solver import RELAX, ROOT, Data, Item, audit, check, current_rule, read_data, solve


def pair(floor=100, receipts=2, cycles=(1, 2, 4)):
    """手で追える小例。AもBも、2週おきが最も良い。1週分の床面積は、どちらも10 m²。"""
    items = {"A": Item(10, 1, 400, 20), "B": Item(5, 2, 200, 20)}
    return Data(items, floor, receipts, cycles)


def tiny(seed):
    """全列挙できる大きさの条件を乱数で作る。3品目。"""
    rng = random.Random(seed)
    items = {
        name: Item(rng.randint(1, 9), rng.randint(1, 3), rng.randint(20, 300), rng.randint(1, 9))
        for name in "ABC"
    }
    need = sum(v.demand * v.size for v in items.values())
    return Data(items, round(need * rng.uniform(0.9, 2.2)), rng.randint(1, 3), (1, 2, 3))


def best(data, names=None):
    """間隔と届く週の組をすべて試し、要望を守る最小の費用を返す。なければ None。"""
    names = list(data.items) if names is None else names
    small = replace(data, items={i: data.items[i] for i in names})
    choices = [(t, f) for t in data.cycles for f in range(t)]
    values = []
    for picked in product(choices, repeat=len(names)):
        found = audit(small, dict(zip(names, picked, strict=True)))
        if not found["problems"]:
            values.append(found["value"])
    return min(values, default=None)


def test_small_case_by_hand():
    """倉庫が広ければ2週おき。狭ければ、届く週をずらして、費用を変えずに収める。"""
    data = pair()
    assert data.items["A"].best_cycle() == pytest.approx(2)
    assert data.items["B"].best_cycle() == pytest.approx(2)
    free = solve(data)
    # A: 400/2 + 20×10×2/2 = 400。B: 200/2 + 20×5×2/2 = 200。
    assert free.value == pytest.approx(600)
    # 同時に届くと 20+20=40 m²。1週ずらすと 20+10=30 m²。
    tight = solve(pair(floor=30))
    assert tight.value == pytest.approx(600) and audit(data, tight.plan)["peak"] == 30
    together = solve(pair(floor=30), shift=False)
    # 片方を毎週にする。Aなら 400+100=500 で合計700、Bなら 200+50=250 で合計650。
    assert together.value == pytest.approx(650)


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """全列挙と照合する。"""
    data = tiny(seed)
    answer, found = best(data), solve(data)
    assert found.status == ("実行不能" if answer is None else "最適")
    if answer is not None:
        checked = audit(data, found.plan)
        assert found.value == pytest.approx(answer) == pytest.approx(checked["value"])
        assert not checked["problems"]


def test_cost_formula():
    """1週間の費用の式 F/T + hdT/2 が、在庫を週ごとに減らした計算と一致する。"""
    for data in map(tiny, range(5)):
        for cycle in (1, 2, 3, 5):
            plan = {i: (cycle, cycle - 1) for i in data.items}
            expected = sum(v.cost(cycle) for v in data.items.values())
            assert audit(data, plan)["value"] == pytest.approx(expected)


def test_rounding_theorem():
    """最も良い間隔から a 倍ずれると、費用は (a + 1/a)/2 倍になる。"""
    item = Item(10, 1, 450, 9)
    star = item.best_cycle()
    assert item.cost(star) == pytest.approx(math.sqrt(2 * 450 * 9 * 10))
    for a in (0.5, 0.8, 1.25, 2):
        assert item.cost(a * star) == pytest.approx(item.cost(star) * (a + 1 / a) / 2)


def test_shift_never_costs_more():
    """届く週をずらせるほうが、同時に届くとみなすより、高くなることはない。"""
    data = read_data()
    for floor in (80, 90, 110):
        apart = solve(replace(data, floor=floor))
        together = solve(replace(data, floor=floor), shift=False)
        assert together.value is None or apart.value <= together.value + 1


def test_base_case():
    """基本条件で、提案が要望を守り、今のやり方より安い。"""
    data = read_data()
    found = solve(data)
    checked = audit(data, found.plan)
    assert found.status == "最適" and not checked["problems"]
    assert checked["value"] == pytest.approx(found.value)
    assert found.value < audit(data, current_rule(data))["value"]


def test_limits_are_inclusive():
    """倉庫も受け取りも、ちょうどまで使える。"""
    assert solve(pair(floor=20)).status == "最適"
    assert solve(pair(floor=19.9)).status == "実行不能"
    assert solve(pair(receipts=1, cycles=(2,))).status == "最適"
    assert solve(pair(receipts=0)).status == "実行不能"


def test_diagnosis_is_smallest():
    """返した量だけ緩めると計画が立ち、それより少ないと立たない。"""
    count = 0
    for seed in range(60):
        data = tiny(seed)
        if best(data) is not None:
            continue
        count += 1
        report = diagnose(data)
        assert "ありません" in report.message() and "未確定" not in report.needs.values()
        floor, receipts, outside = (report.needs[name] for name in RELAX)
        if floor:
            assert best(replace(data, floor=data.floor + floor[0] + 1e-4)) is not None
            assert best(replace(data, floor=data.floor + floor[0] - 0.01)) is None
        if receipts:
            assert best(replace(data, receipts=data.receipts + round(receipts[0]))) is not None
            assert best(replace(data, receipts=data.receipts + round(receipts[0]) - 1)) is None
        kept = [i for i in data.items if i not in outside[1]]
        assert not kept or best(data, kept) is not None
    assert count >= 5


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("items.csv", "段ボール箱・大,60", "段ボール箱・大,0"),
        ("items.csv", "段ボール箱・中", "段ボール箱・大"),
        ("items.csv", "size_m2", "size"),
        ("items.csv", "ウエス,18", "ウエス,1.8"),
        ("settings.json", '"receipts": 6', '"receipts": 6.5'),
        ("settings.json", '"floor_m2": 70', '"floor_m2": -70'),
    ],
)
def test_bad_input(tmp_path, name, old, new):
    """不備のある入力を、求解の前に止める。"""
    for file in ("items.csv", "settings.json"):
        shutil.copy(ROOT / file, tmp_path / file)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert old in text
    (tmp_path / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_empty_input():
    """品目がなければ、止める。"""
    with pytest.raises(ValueError):
        check(replace(pair(), items={}))
