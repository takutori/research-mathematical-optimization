"""訪問計画の求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import combinations, permutations

import pytest

from src.diagnose import diagnose
from src.evaluate import TROUBLES, random_day
from src.solver import (
    RELAX,
    ROOT,
    Customer,
    Data,
    by_hand,
    check,
    distance,
    read_data,
    solve,
    timeline,
)

DAY = {
    "start": 540,
    "end": 1050,
    "lunch_from": 690,
    "lunch_to": 780,
    "lunch_minutes": 60,
}


def small():
    """問題設定の小例。昼休みはない。"""
    customers = (
        Customer("A", 0, 0, 60, 540, 600, 3, False),
        Customer("B", 0, 0, 60, 600, 630, 3, False),
        Customer("C", 0, 0, 40, 540, 720, 4, False),
    )
    travel = ((0, 20, 20, 20), (20, 0, 20, 15), (20, 20, 0, 10), (20, 15, 10, 0))
    return Data((0, 0), customers, travel, 540, 720, 540, 720, 0)


def every(data):
    """すべての客先の組、順番、昼休みの場所を試し、(点, -移動時間) の最大を返す。"""
    best, names = None, range(1, len(data.customers) + 1)
    for size in range(1, len(data.customers) + 1):
        for chosen in combinations(names, size):
            for order in permutations(chosen):
                if any(not timeline(data, order, p)[2] for p in (0, *order)):
                    points = sum(data.customers[i - 1].points for i in order)
                    best = max(best or (-1, 0), (points, -distance(data, order)))
    return best


def test_small_example():
    """BとCを、C、Bの順に回る。7点、移動50分。"""
    found = solve(small())
    assert (found.order, found.points, found.travel) == ((3, 2), 7, 50)


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """客先5件の乱数の例で、全列挙と一致する。強い式がなくても同じ。"""
    data = random_day(random.Random(seed), 5, must=0.4)
    best = every(data)
    for strong in (True, False):
        found = solve(data, strong=strong)
        if best is None:
            assert found.status == "実行不能"
        else:
            assert found.status == "最適"
            assert (found.points, -found.travel) == best
            assert not timeline(data, found.order, found.lunch)[2]


@pytest.mark.parametrize("seed", range(40))
def test_detour_can_be_faster(seed):
    """直接行くより寄り道が早い移動時間の表でも、全列挙と一致する。"""
    rng = random.Random(seed)
    base = random_day(rng, 5, must=0.2)
    travel = [[rng.choice((5, 10, 60, 120)) if i != j else 0 for j in range(6)] for i in range(6)]
    data = replace(base, travel=tuple(map(tuple, travel)))
    found, best = solve(data), every(data)
    assert (best is None) == (found.status == "実行不能")
    if best:
        assert (found.points, -found.travel) == best


def tight(rng):
    """必須だけの、時間の厳しい例。"""
    data = random_day(rng, 5, must=1)
    return replace(data, end=rng.choice((900, 960, 1050)))


@pytest.mark.parametrize("seed", range(20))
def test_relaxed_amounts_match_enumeration(seed):
    """緩める量の最小値が、全列挙と一致する。"""
    data = tight(random.Random(seed))
    everyone = tuple(range(1, 6))
    late, over = [], []
    for order in permutations(everyone):
        for place in (0, *order):
            rows, back, problems = timeline(data, order, place)
            if any("昼休み" in p for p in problems):
                continue
            delays = [max(a - data.customers[i - 1].late, 0) for k, i, a, _ in rows if k == "作業"]
            if back <= data.end:
                late.append(sum(delays))
            if not sum(delays):
                over.append(max(back - data.end, 0))
    for name, amounts in (("約束を遅らせてもらう", late), ("残業する", over)):
        found = solve(data, relax=name)
        if amounts:
            assert found.amount == pytest.approx(min(amounts), abs=1e-3)
        else:
            assert found.status == "実行不能"
    count = solve(data, relax="必須を別の日に回す")
    free = every(replace(data, customers=tuple(replace(v, must=False) for v in data.customers)))
    assert (count.status == "実行不能") == (free is None)


def one(**changes):
    """客先が1件だけの例。移動は30分。"""
    customer = replace(Customer("A", 0, 0, 60, 540, 570, 1, True), **changes)
    return Data((0, 0), (customer,), ((0, 30), (30, 0)), **DAY)


def test_exact_window_is_allowed():
    """約束の時刻ちょうどに着くのは認め、1分でも遅れると認めない。"""
    assert solve(one()).status == "最適"
    assert solve(one(late=569)).status == "実行不能"
    assert solve(one(late=569), relax="約束を遅らせてもらう").amount == 1


def test_exact_end_is_allowed():
    """終業ちょうどに戻るのは認める。1分短いと、残業が1分要る。"""
    data = one(early=900, late=960)
    assert solve(replace(data, end=990)).status == "最適"
    assert solve(replace(data, end=989)).status == "実行不能"
    assert solve(replace(data, end=989), relax="残業する").amount == 1


def test_waits_for_window():
    """早く着いたら待つ。"""
    rows, _, problems = timeline(one(early=600, late=600), (1,), 1)
    assert ("待ち", 1, 570, 600) in rows and not problems


@pytest.mark.parametrize("name", list(TROUBLES)[:3])
def test_diagnosis_amount_is_minimal(name):
    """回れない条件では、原因と、少なくとも一つの対応を返す。"""
    report = diagnose(TROUBLES[name](read_data()))
    assert report.causes and set(report.needs) == set(RELAX)
    assert any(v.status == "最適" for v in report.needs.values())


def test_base_case():
    """基本条件の解が要望を守り、今のやり方以上になる。"""
    data = read_data()
    found, (order, lunch) = solve(data), by_hand(data)
    assert not timeline(data, found.order, found.lunch)[2]
    assert not timeline(data, order, lunch)[2]
    assert found.points >= sum(data.customers[i - 1].points for i in order)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, customers=()),
        lambda d: replace(d, customers=(d.customers[0], *d.customers[:-1])),
        lambda d: replace(d, travel=d.travel[:-1]),
        lambda d: replace(d, travel=tuple(tuple(0 for _ in row) for row in d.travel)),
        lambda d: replace(d, customers=(replace(d.customers[0], minutes=-1), *d.customers[1:])),
        lambda d: replace(d, customers=(replace(d.customers[0], late=0), *d.customers[1:])),
        lambda d: replace(d, end=d.start),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))


def test_files_match_the_builder():
    """入力の表に、客先と同じ数の行がある。"""
    assert len((ROOT / "travel.csv").read_text(encoding="utf-8").splitlines()) == 18
