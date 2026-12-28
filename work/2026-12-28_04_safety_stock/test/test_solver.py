"""在庫の置き場所を、全列挙と、モデルを使わない検算で確かめる。"""

import math
import random
import shutil
from dataclasses import replace
from itertools import combinations, product

import pytest

from src.diagnose import diagnose
from src.solver import (
    RELAX,
    ROOT,
    Data,
    Product,
    Stage,
    audit,
    check,
    current_rule,
    read_data,
    solve,
)


def small(shelf=0, capacity=1e6, promise=0, most=3):
    """手で追える小例。原料・部品・製品が3日ずつ、保管費は1・2・5円、zσ=1。"""
    stages = {i: Stage(shelf, capacity) for i in ("製品", "部品", "原料")}
    return Data(
        {"P": Product(1, promise, 1)},
        stages,
        {("P", i): 3 for i in stages},
        {("P", "製品"): 5, ("P", "部品"): 2, ("P", "原料"): 1},
        1,
        most,
    )


def tiny(seed):
    """全列挙できる大きさの条件を乱数で作る。2製品、3工程。"""
    rng = random.Random(seed)
    names = ("後", "中", "前")
    products = {p: Product(rng.randint(1, 9), rng.randint(0, 3), rng.randint(1, 3)) for p in "AB"}
    stages = {i: Stage(rng.randint(0, 40), rng.randint(5, 60), rng.random() > 0.2) for i in names}
    keys = [(p, i) for p in products for i in names]
    prices = {key: rng.randint(1, 4) * (3 - names.index(key[1])) for key in keys}
    return Data(
        products, stages, {k: rng.randint(1, 3) for k in keys}, prices, 1, rng.randint(1, 3)
    )


def covers(data, p):
    """製品 p の、備える日数の決め方をすべて並べる。納期は約束の日数まで。"""
    names = list(data.stages)
    for lead in product(*(range(data.reach(p, i) + 1) for i in names)):
        after = (*lead[1:], 0)
        x = [b + data.days[p, i] - a for i, a, b in zip(names, lead, after, strict=True)]
        if min(x) >= 0 and lead[0] <= data.products[p].promise:
            yield dict(zip(((p, i) for i in names), x, strict=True))


def best(data):
    """棚と日数のすべての組を試し、要望を守る最小の費用を返す。なければ None。"""
    options = [list(covers(data, p)) for p in data.products]
    values = []
    for n in range(data.max_shelves + 1):
        for shelves in combinations(data.stages, n):
            fit = [
                [c for c in o if all(k[1] in shelves or not v for k, v in c.items())]
                for o in options
            ]
            for pair in product(*fit):
                found = audit(data, shelves, pair[0] | pair[1])
                if not found["problems"]:
                    values.append(found["value"])
    return min(values, default=None)


def test_small_case_by_hand():
    """部品に6日、製品に3日が最も安い。棚が1つ6円なら、製品だけに9日になる。"""
    found = solve(small())
    assert found.value == pytest.approx(2 * math.sqrt(6) + 5 * math.sqrt(3))
    assert found.cover == {("P", "製品"): 3, ("P", "部品"): 6, ("P", "原料"): 0}
    dear = solve(small(shelf=6))
    assert dear.shelves == ("製品",) and dear.value == pytest.approx(6 + 15)
    wait = solve(small(promise=3))
    assert wait.value == pytest.approx(2 * math.sqrt(6))
    assert [x for x in wait.cover.values() if x] == [6]


def test_sos_is_needed():
    """隣り合う点だけを使う条件を外すと、ありえないほど安い答えが出る。"""
    data = read_data()
    loose, right = solve(data, sos=False), solve(data)
    assert loose.value < right.value - 1000
    assert audit(data, loose.shelves, loose.cover)["value"] > loose.value + 1000


@pytest.mark.parametrize("seed", range(30))
def test_matches_enumeration(seed):
    """全列挙と照合する。"""
    data = tiny(seed)
    answer, found = best(data), solve(data)
    assert found.status == ("実行不能" if answer is None else "最適")
    if answer is not None:
        checked = audit(data, found.shelves, found.cover)
        assert found.value == pytest.approx(answer) == pytest.approx(checked["value"])
        assert not checked["problems"]


def test_base_case():
    """基本条件で、提案が要望を守り、今の持ち方より安い。"""
    data = read_data()
    found = solve(data)
    checked = audit(data, found.shelves, found.cover)
    assert found.status == "最適" and not checked["problems"]
    assert checked["value"] == pytest.approx(found.value, abs=1)
    ruled = audit(data, *current_rule(data))
    assert found.value < ruled["value"] and set(ruled["lead"].values()) == {0}
    assert solve(data, relaxed=True).value <= found.value


def test_capacity_is_inclusive():
    """棚は、ちょうどまで使える。"""
    need = 3.0
    data = small(capacity=need, most=1)
    assert solve(data).status == "最適"
    assert solve(small(capacity=need - 0.01, most=1)).status == "実行不能"


def relaxed_by(data, name, need):
    """診断の答えのとおりに条件を緩めた入力を作る。"""
    amount, detail = need
    if name == RELAX[1]:
        return replace(data, max_shelves=data.max_shelves + round(amount))
    if name == RELAX[2]:
        later = {p: replace(v, promise=v.promise + round(amount)) for p, v in data.products.items()}
        return replace(data, products=later)
    changed = dict(data.stages)
    for i, more in detail:
        s = changed[i]
        if name == RELAX[0]:
            changed[i] = replace(s, capacity=s.capacity + more + 1e-4)
        else:
            changed[i] = replace(s, allowed=True)
    return replace(data, stages=changed)


def test_diagnosis_is_enough():
    """返した量だけ緩めると、計画が立つ。納期と棚の数は、一つ少ないと立たない。"""
    seen = set()
    for seed in range(60):
        data = tiny(seed)
        if best(data) is not None:
            continue
        report = diagnose(data)
        assert "ありません" in report.message() and "未確定" not in report.needs.values()
        for name, need in report.needs.items():
            if need is None:
                continue
            seen.add(name)
            assert best(relaxed_by(data, name, need)) is not None
            if name in RELAX[1:3]:
                assert best(relaxed_by(data, name, (need[0] - 1, []))) is None
    assert seen == set(RELAX)


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("products.csv", "シリンダA,24", "シリンダA,-1"),
        ("products.csv", "シリンダB", "シリンダA"),
        ("stages.csv", "allowed", "ok"),
        ("routes.csv", "バルブC,組立", "バルブC,塗装"),
        ("routes.csv", "シリンダA,組立,2", "シリンダA,組立,2.5"),
        ("settings.json", '"max_shelves": 3', '"max_shelves": -1'),
    ],
)
def test_bad_input(tmp_path, name, old, new):
    """不備のある入力を、求解の前に止める。"""
    for file in ("products.csv", "stages.csv", "routes.csv", "settings.json"):
        shutil.copy(ROOT / file, tmp_path / file)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert old in text
    (tmp_path / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_empty_input():
    """製品がなければ、止める。"""
    with pytest.raises(ValueError):
        check(replace(small(), products={}))
