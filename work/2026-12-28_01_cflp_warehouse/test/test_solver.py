"""倉庫の計画を、全列挙と、モデルを使わない検算で確かめる。"""

import random
import shutil
from dataclasses import replace
from itertools import pairwise, product

import pytest

from src.diagnose import diagnose
from src.solver import (
    RELAX,
    ROOT,
    Customer,
    Data,
    Site,
    audit,
    check,
    current_rule,
    read_data,
    solve,
)


class Line(Data):
    """小例。一直線に並ぶ点の間の距離を、緯度の差（1度を1 kmとみなす）で測る。"""

    def distance(self, i, j):
        """得意先と候補地の間の距離（km）を返す。"""
        return abs(self.customers[i].lat - self.sites[j].lat)


def small(capacity=100, limit=99):
    """手で追える小例。4社が10トンずつ。運賃は1トン・1 kmで1円、固定費は100円。"""
    places = {"A": 0, "B": 2, "C": 10, "D": 12}
    return Line(
        {i: Customer(km, 0, 10) for i, km in places.items()},
        {i: Site(km, 0, 100, capacity) for i, km in places.items()},
        1,
        limit,
    )


def tiny(seed):
    """全列挙できる大きさの条件を乱数で作る。5社、候補地3か所。"""
    rng = random.Random(seed)
    return Data(
        {
            f"C{n}": Customer(rng.uniform(35, 37), rng.uniform(138, 140), rng.randint(5, 30))
            for n in range(5)
        },
        {
            f"W{n}": Site(
                rng.uniform(35, 37),
                rng.uniform(138, 140),
                rng.randint(1000, 60000),
                rng.randint(20, 70),
            )
            for n in range(3)
        },
        rng.choice([5, 20, 60]),
        rng.randint(110, 250),
    )


def best(data):
    """すべての受け持ちを試し、要望を守る最小の費用を返す。なければ None。"""
    values = []
    for sites in product(data.sites, repeat=len(data.customers)):
        share = {pair: 1 for pair in zip(data.customers, sites, strict=True)}
        found = audit(data, set(sites), share)
        if not found["problems"]:
            values.append(found["value"])
    return min(values, default=None)


def test_small_case_by_hand():
    """小例の最適は、2か所で240円。上限が15トンなら4か所で400円、分けてよければ350円。"""
    assert [solve(small(), count=n).value for n in (1, 2, 3, 4)] == [300, 240, 320, 400]
    assert solve(small()).value == 240
    assert solve(small(15)).value == 400
    split = solve(small(15), split=True)
    assert split.value == pytest.approx(350)
    assert not audit(small(15), split.opened, split.share, True)["problems"]


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """強い式と弱い式を、全列挙と照合する。"""
    data = tiny(seed)
    answer = best(data)
    for strong in (True, False):
        found = solve(data, strong=strong)
        assert found.status == ("実行不能" if answer is None else "最適")
        if answer is not None:
            assert found.value == pytest.approx(answer)
            checked = audit(data, found.opened, found.share)
            assert checked["value"] == pytest.approx(answer) and not checked["problems"]


@pytest.mark.parametrize("seed", range(10))
def test_bounds_are_ordered(seed):
    """弱い式の下界 ≤ 強い式の下界 ≤ 分けてよい場合 ≤ 分けない場合。"""
    data = tiny(seed)
    if best(data) is None:
        pytest.skip("届け方がない")
    values = [
        solve(data, relaxed=True, strong=False).value,
        solve(data, relaxed=True).value,
        solve(data, split=True).value,
        solve(data).value,
    ]
    assert all(a <= b + 1e-3 for a, b in pairwise(values))


def test_base_case():
    """基本条件で、提案が要望を守り、現行ルールより安い。"""
    data = read_data()
    found = solve(data)
    checked = audit(data, found.opened, found.share)
    ruled = audit(data, *current_rule(data))
    assert found.status == "最適" and not checked["problems"] and not ruled["problems"]
    assert checked["value"] == pytest.approx(found.value)
    assert found.value < ruled["value"]


def test_limits_are_inclusive():
    """距離も能力も、上限ちょうどまで使える。少しでも足りなければ使えない。"""
    data = Line({"A": Customer(0, 0, 10)}, {"W": Site(5, 0, 1, 10)}, 1, 5)
    assert solve(data).status == "最適"
    assert solve(replace(data, limit_km=4.9)).status == "実行不能"
    assert solve(replace(data, sites={"W": Site(5, 0, 1, 9)})).status == "実行不能"


def relaxed_by(data, name, amount, detail):
    """診断の答えのとおりに条件を緩めた入力を作る。"""
    if name == RELAX[0]:
        return replace(data, limit_km=data.limit_km + amount)
    if name == RELAX[1]:
        wide = {j: replace(data.sites[j], capacity=data.sites[j].capacity + n) for j, n in detail}
        return replace(data, sites=data.sites | wide)
    gone = {i for i, _ in detail}
    return replace(data, customers={i: c for i, c in data.customers.items() if i not in gone})


def test_diagnosis_is_enough_and_smallest():
    """返した量だけ緩めると計画が立つ。距離は、1 km少ないと立たない。"""
    seen = set()
    for seed in range(120):
        data = tiny(seed)
        if best(data) is not None:
            continue
        report = diagnose(data)
        assert "ありません" in report.message() and "未確定" not in report.needs.values()
        for name, need in report.needs.items():
            if need is None:
                continue
            seen.add(name)
            amount, detail = need
            assert amount > 0
            if name == RELAX[2]:
                assert solve(data, split=True).status == "最適"
                continue
            fixed = relaxed_by(data, name, amount, detail)
            assert not fixed.customers or best(fixed) is not None
            if name == RELAX[0]:
                assert best(replace(data, limit_km=data.limit_km + amount - 1)) is None
    assert seen == set(RELAX)


def test_causes():
    """数えれば分かる原因を、言葉で返す。"""
    assert "能力" in diagnose(small(9)).causes
    assert "大口" in diagnose(small(9)).causes
    far = replace(small(), sites={"A": Site(0, 0, 1, 100)}, limit_km=5)
    assert "C、D" in diagnose(far).causes["距離"]


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("customers.csv", "260", "0"),
        ("customers.csv", "260", "2.5"),
        ("customers.csv", "山形,", "仙台,"),
        ("sites.csv", "3400000", "-1"),
        ("sites.csv", "capacity_t", "size"),
        ("settings.json", "200", "-5"),
    ],
)
def test_bad_input(tmp_path, name, old, new):
    """不備のある入力を、求解の前に止める。"""
    for file in ("customers.csv", "sites.csv", "settings.json"):
        shutil.copy(ROOT / file, tmp_path / file)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert old in text
    (tmp_path / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_empty_input():
    """得意先か候補地がなければ、止める。"""
    with pytest.raises(ValueError):
        check(replace(small(), customers={}))
