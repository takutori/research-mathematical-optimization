"""生産と配送の分担を、小例の全列挙と独立な検算で確かめる。"""

import itertools
import random
import shutil
from dataclasses import replace

import pytest

from src.diagnose import diagnose
from src.evaluate import scaled
from src.rule import current_rule
from src.solver import RELAX, ROOT, Data, audit, read_data, solve


def small(capacity=100, least=3):
    """東西の2工場、東西の2地域、2製品の小例を作る。"""
    return Data(
        demand={("東", "茶"): 4, ("東", "水"): 2, ("西", "茶"): 4, ("西", "水"): 2},
        freight={("東工場", "東"): 1, ("東工場", "西"): 3, ("西工場", "東"): 3, ("西工場", "西"): 1},
        lines={(j, k): (10, 20, 5, least) for j in ("東工場", "西工場") for k in ("茶", "水")},
        capacity={"東工場": capacity, "西工場": capacity},
    )


def random_case(seed):
    """2工場・2地域・2製品の、全列挙できる入力を乱数で作る。"""
    rng = random.Random(seed)
    plants, regions, products = "甲乙", "東西", "茶水"
    lines = {
        (j, k): (rng.randint(1, 3), rng.randint(0, 3), rng.randint(0, 9), rng.randint(0, 3))
        for j in plants
        for k in products
        if j == "甲" or rng.random() < 0.7
    }
    return Data(
        {(i, k): rng.randint(0, 3) for i in regions for k in products},
        {(j, i): rng.randint(1, 9) for j in plants for i in regions},
        lines,
        {j: rng.randint(6, 16) for j in plants},
    )


def enumerate_best(data):
    """需要ごとに、甲から送る枚数を全列挙し、最小費用を求める。"""
    keys, best = list(data.demand), None
    for plan in itertools.product(*(range(data.demand[key] + 1) for key in keys)):
        ship = {}
        for (i, k), v in zip(keys, plan, strict=True):
            ship |= {(i, "甲", k): v, (i, "乙", k): data.demand[i, k] - v}
        checked = audit(data, {key: v for key, v in ship.items() if v})
        if not checked["problems"] and (best is None or checked["cost_yen"] < best):
            best = checked["cost_yen"]
    return best


def test_small_case():
    """工場ごとに1製品へ絞る手計算と一致する。"""
    found = solve(small())
    assert (found.status, found.cost_yen) == ("最適", 34)
    assert len(audit(small(), found.ship)["made"]) == 2


@pytest.mark.parametrize("seed", range(60))
def test_enumeration(seed):
    """全列挙の最小費用、または実行不能と一致する。"""
    data = random_case(seed)
    found, best = solve(data), enumerate_best(data)
    assert found.cost_yen == best
    assert found.status == ("実行不能" if best is None else "最適")


@pytest.mark.parametrize("seed", range(12))
def test_audit_on_random_changes(seed):
    """条件を変えても、提案が独立の検算に合格し、現行ルールより高くならない。"""
    rng = random.Random(seed)
    products = {k: rng.uniform(0.95, 1.1) for k in read_data().products}
    data = scaled(read_data(), 0.95, least=100, products=products)
    found = solve(data)
    checked = audit(data, found.ship)
    assert not checked["problems"] and not checked["missing"]
    assert checked["cost_yen"] == found.cost_yen
    assert solve(data, linear=True).cost_yen <= found.cost_yen + 1e-6
    ship, missing = current_rule(data)
    ruled = audit(data, ship)
    assert not ruled["problems"]
    assert missing or found.cost_yen <= ruled["cost_yen"]


def test_exact_time():
    """時間がちょうど足りれば解け、1分減らすと実行不能になる。"""
    assert solve(small(capacity=100)).status == "最適"
    assert solve(small(capacity=99)).status == "実行不能"


def test_exact_lot():
    """需要と同じ最低ロットなら解け、1枚上げると実行不能になる。"""
    assert solve(small(least=4)).status == "最適"
    assert solve(small(least=5)).status == "実行不能"


@pytest.mark.parametrize("seed", range(60))
def test_least_relaxation(seed):
    """返された量で計画が立ち、合計を1減らすと計画が立たない。"""
    data = random_case(seed)
    if solve(data).status == "最適":
        return
    names = list(data.capacity)

    def overtime(total):
        return any(
            enumerate_best(
                replace(data, capacity={"甲": data.capacity["甲"] + a, "乙": data.capacity["乙"] + total - a})
            )
            is not None
            for a in range(total + 1)
        )

    need = solve(data, RELAX[0])
    if need.status == "最適":
        amount = sum(need.extra.values())
        assert overtime(amount) and not overtime(amount - 1) and names
    need = solve(data, RELAX[3])
    amount = sum(need.extra.values())
    cuts = itertools.product(*(range(d + 1) for d in data.demand.values()))
    best = min(
        sum(cut)
        for cut in cuts
        if enumerate_best(
            replace(data, demand={k: d - c for (k, d), c in zip(data.demand.items(), cut, strict=True)})
        )
        is not None
    )
    assert amount == best


def test_least_lot():
    """最低ロットを下げる量は、足りない枚数の合計に一致する。"""
    need = solve(small(least=5), "最低ロットを下げる")
    assert sum(need.extra.values()) == 1


def test_message():
    """原因と必要な量を文にする。"""
    text = diagnose(scaled(read_data(), 0.8)).message()
    assert "紅茶の需要は合計143枚" in text and "最低ロットを下げる: 合計7" in text
    text = diagnose(scaled(read_data(), 1.2)).message()
    assert "工場の時間が足りません" in text and "それだけでは解決しない" in text


@pytest.mark.parametrize(
    "change",
    [
        {"demand": {}},
        {"demand": {("東", "茶"): 1, ("西", "水"): 1}},
        {"demand": {("東", "茶"): -1, ("東", "水"): 1}},
        {"freight": {("東工場", "東"): 1}},
        {"lines": {("東工場", "茶"): (0, 1, 1, 1)}},
        {"lines": {("東工場", "茶"): (1, 1, 1, 1)}},
        {"lines": {("北工場", "茶"): (1, 1, 1, 1)}},
        {"capacity": {}},
    ],
)
def test_bad_input(change):
    """不備のある入力を拒む。"""
    with pytest.raises(ValueError):
        solve(replace(small(), **change))


@pytest.mark.parametrize(
    ("old", "new"), [("緑茶,75", "緑茶,"), ("緑茶,75", "緑茶,1.5"), ("東北,緑茶", "北海道,緑茶")]
)
def test_bad_file(tmp_path, old, new):
    """欠損、整数でない値、重複のあるファイルを拒む。"""
    for name in ("demand.csv", "freight.csv", "lines.csv", "settings.json"):
        shutil.copy(ROOT / name, tmp_path)
    path = tmp_path / "demand.csv"
    text = path.read_text(encoding="utf-8-sig")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_repeatable():
    """続けて解いても、前の結果が混ざらない。"""
    data = read_data()
    before = solve(data).cost_yen
    solve(scaled(data, 0.9))
    assert solve(data).cost_yen == before
