"""ハブの計画を、全列挙と、モデルを使わない検算で確かめる。"""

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
    Office,
    audit,
    check,
    current_rule,
    read_data,
    solve,
)


class Line(Data):
    """小例。一直線に並ぶ点の間の距離を、緯度の差（1度を1 kmとみなす）で測る。"""

    def distance(self, i, j):
        """営業所の間の距離（km）を返す。"""
        return abs(self.offices[i].lat - self.offices[j].lat)


def small(links):
    """手で追える小例。ハブはBとC。中間のEから、AとDへ1台ずつ送る。"""
    offices = {
        "A": Office(0, 0),
        "B": Office(2, 0, True, 9),
        "C": Office(10, 0, True, 9),
        "D": Office(12, 0),
        "E": Office(6, 0),
    }
    return Line(offices, {("E", "A"): 1, ("E", "D"): 1}, 2, links, 1, 0.5, 1)


def tiny(seed, capacity=None):
    """全列挙できる大きさの条件を乱数で作る。営業所5か所、候補3か所。"""
    rng = random.Random(seed)
    names = "ABCDE"
    flows = {(i, j): rng.randint(0, 6) for i in names for j in names if i != j}
    offices = {
        i: Office(
            rng.uniform(33, 38),
            rng.uniform(131, 141),
            i in "ABC",
            capacity(rng) if capacity else sum(flows.values()),
        )
        for i in names
    }
    hubs = rng.randint(1, 3)
    return Data(offices, flows, hubs, rng.randint(1, hubs), 20, rng.choice([0, 6, 12, 20]), 20)


def best(data):
    """ハブと使い分けをすべて試し、最小の費用を返す。能力の上限がないときに使う。"""
    values = []
    for hubs in combinations(data.candidates(), data.hubs):
        choices = [
            [
                used
                for n in range(1, data.links + 1)
                for used in combinations(hubs, n)
                if i not in hubs or i in used
            ]
            for i in data.offices
        ]
        for picked in product(*choices):
            uses = dict(zip(data.offices, picked, strict=True))
            values.append(
                sum(
                    n * min(data.cost(i, j, k, m) for k in uses[i] for m in uses[j])
                    for (i, j), n in data.flows.items()
                )
            )
    return min(values)


def test_small_case_by_hand():
    """小例の費用は、使えるハブが1か所なら16、2か所なら12。"""
    assert solve(small(1)).value == pytest.approx(16)
    found = solve(small(2))
    assert found.value == pytest.approx(12)
    assert found.uses["E"] == ("B", "C")
    assert found.routes == {("E", "A", "B", "B"): 1, ("E", "D", "C", "C"): 1}


@pytest.mark.parametrize("seed", range(30))
def test_matches_enumeration(seed):
    """二つの式を、全列挙と照合する。"""
    data = tiny(seed)
    answer = best(data)
    for form in ("compact", "paths"):
        found = solve(data, form=form)
        assert found.status == "最適" and found.value == pytest.approx(answer, abs=1)
        checked = audit(data, found.uses, found.routes)
        assert not checked["problems"] and checked["value"] == pytest.approx(answer, abs=1)


@pytest.mark.parametrize("seed", range(40))
def test_forms_agree_with_capacity(seed):
    """能力の上限があるとき、二つの式の答えと、検算の結果が一致する。"""
    data = tiny(seed, lambda rng: rng.randint(10, 40))
    first, second = solve(data), solve(data, form="paths")
    assert first.status == second.status
    if first.value is not None:
        assert first.value == pytest.approx(second.value, abs=1)
        for found in (first, second):
            checked = audit(data, found.uses, found.routes)
            assert not checked["problems"] and checked["value"] == pytest.approx(found.value)


def test_base_case():
    """基本条件で、提案が要望を守り、使えるハブが増えるほど費用が下がる。"""
    data = read_data()
    ruled = audit(data, *current_rule(data))
    assert not ruled["problems"]
    values = [ruled["value"]]
    for links in (1, 2, 3):
        case = replace(data, links=links)
        found = solve(case)
        checked = audit(case, found.uses, found.routes)
        assert found.status == "最適" and not checked["problems"]
        assert checked["value"] == pytest.approx(found.value)
        values.append(found.value)
    assert values[0] > values[1] > values[2] >= values[3] - 1


def test_capacity_is_inclusive():
    """能力は上限ちょうどまで使える。1台でも足りなければ使えない。"""
    offices = {"A": Office(0, 0, True, 3), "B": Office(5, 0)}
    data = Line(offices, {("A", "B"): 1, ("B", "A"): 2}, 1, 1, 1, 1, 1)
    assert solve(data).status == "最適"
    short = replace(data, offices=offices | {"A": Office(0, 0, True, 2)})
    assert solve(short).status == "実行不能"
    assert diagnose(short).needs[RELAX[2]] == (1, [("A", 1)])


def loosen(data, name, amount, detail):
    """診断の答えのとおりに条件を緩めた入力を作る。"""
    if name == RELAX[0]:
        return replace(data, hubs=data.hubs + amount)
    if name == RELAX[1]:
        return replace(data, links=data.links + amount)
    wide = {k: replace(data.offices[k], capacity=data.offices[k].capacity + n) for k, n in detail}
    return replace(data, offices=data.offices | wide)


def test_diagnosis_is_enough_and_smallest():
    """返した量だけ緩めると運べる。1単位少ないと運べない。"""
    seen = set()
    for seed in range(60):
        data = tiny(seed, lambda rng: rng.randint(10, 40))
        if solve(data).status != "実行不能":
            continue
        report = diagnose(data)
        assert "ありません" in report.message() and "未確定" not in report.needs.values()
        for name, need in report.needs.items():
            if need is None:
                continue
            seen.add(name)
            amount, detail = need
            assert amount > 0
            assert solve(loosen(data, name, amount, detail)).status == "最適"
            if name != RELAX[2] and amount > 1:
                assert solve(loosen(data, name, amount - 1, detail)).status == "実行不能"
    assert seen == set(RELAX)


def test_causes():
    """候補の不足と、能力の不足を区別する。"""
    data = read_data()
    assert "候補" in diagnose(replace(data, hubs=7)).causes
    double = {pair: 2 * n for pair, n in data.flows.items()}
    assert "能力" in diagnose(replace(data, flows=double)).causes


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("offices.csv", "新潟,", "仙台,"),
        ("offices.csv", "1,600,1", "1,-600,1"),
        ("offices.csv", "candidate", "hub"),
        ("flows.csv", "仙台,新潟", "仙台,仙台"),
        ("flows.csv", "仙台,新潟", "仙台,札幌"),
        ("flows.csv", "仙台,東京", "仙台,新潟"),
        ("settings.json", '"hubs": 3', '"hubs": 0'),
        ("settings.json", '"trunk": 10', '"trunk": 30'),
    ],
)
def test_bad_input(tmp_path, name, old, new):
    """不備のある入力を、求解の前に止める。"""
    for file in ("offices.csv", "flows.csv", "settings.json"):
        shutil.copy(ROOT / file, tmp_path / file)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert old in text
    (tmp_path / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_empty_input():
    """荷物がなければ、止める。"""
    with pytest.raises(ValueError):
        check(replace(small(1), flows={}))
