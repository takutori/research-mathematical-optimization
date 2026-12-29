"""ごみ収集の求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import product

import pytest

from src.diagnose import RELAX, diagnose
from src.evaluate import TROUBLES, city, scaled
from src.solver import (
    Data,
    Road,
    aggregate,
    audit,
    by_hand,
    check,
    fewest,
    islands,
    pack,
    read_data,
    route,
    solve,
)


def small(trucks=2, capacity=5):
    """問題設定の小例。工場1から2と3へ道が伸び、2–4、3–4、2–3 がつながる。単位は km と t。"""
    ends = ((0, 1, 2000, 0), (0, 2, 2000, 0), (1, 2, 1000, 1), (1, 3, 3000, 4), (2, 3, 3000, 4))
    places = tuple((str(i + 1), 0, 0) for i in range(4))
    return Data(places, tuple(Road(*r) for r in ends), 0, trucks, capacity, 25, 6)


def tiny(rng):
    """場所5か所、道7本、ごみのある道4〜5本、2〜3台の乱数の例。"""
    ends = [(i, rng.randrange(i)) for i in range(1, 5)]
    ends += rng.sample([(a, b) for a in range(5) for b in range(a) if (a, b) not in ends], 3)
    jobs = rng.sample(range(7), rng.randint(4, 5))
    roads = tuple(
        Road(a, b, rng.randint(1, 6), rng.randint(1, 5) if e in jobs else 0)
        for e, (a, b) in enumerate(ends)
    )
    places = tuple((str(i), 0, 0) for i in range(5))
    return Data(places, roads, 0, rng.randint(2, 3), rng.randint(5, 8), 25, 6)


def every(data):
    """割り当てをすべて試し、車ごとの最小の空走行を、回数0〜2の全列挙で求める。"""
    memo = {}

    def one(done):
        """1台が done の道を集めるときの、最小の空走行。"""
        if done not in memo:
            best = None
            for times in product(range(3), repeat=len(data.roads)):
                empty = sum(r.meters * k for r, k in zip(data.roads, times, strict=True))
                if best is not None and empty >= best:
                    continue
                degree = [0] * len(data.places)
                for e, r in enumerate(data.roads):
                    for i in (r.a, r.b):
                        degree[i] += times[e] + (e in done)
                used = [e for e, k in enumerate(times) if k or e in done]
                if all(d % 2 == 0 for d in degree) and not islands(data, used):
                    best = empty
            memo[done] = best
        return memo[done]

    best = None
    for owner in product(range(data.trucks), repeat=len(data.jobs)):
        groups = [
            tuple(e for e, k in zip(data.jobs, owner, strict=True) if k == t)
            for t in range(data.trucks)
        ]
        if all(sum(data.roads[e].kg for e in g) <= data.capacity for g in groups):
            empty = sum(one(g) for g in groups)
            best = empty if best is None else min(best, empty)
    return best


def test_small_example():
    """空走行は、9t積み1台で4km、5t積み2台で14km、4t積み3台で18km。4t積み2台では集めきれない。"""
    assert solve(small(2, 4)).status == "実行不能"
    for trucks, capacity, empty in ((1, 9, 4000), (2, 5, 14000), (3, 4, 18000)):
        data = small(trucks, capacity)
        assert solve(data).empty_m == every(data) == empty


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """乱数の小例で、割り当てと順路の全列挙と一致する。強い式がなくても同じ。"""
    data = tiny(random.Random(seed))
    best = every(data)
    for strong in (True, False):
        found = solve(data, strong=strong)
        if best is None:
            assert found.status == "実行不能"
            continue
        plan = [route(data, *p) for p in found.plans]
        assert found.status == "最適" and found.empty_m == best
        empty, _, problems = audit(data, plan)
        assert empty == best and not problems
    if best is not None:
        assert aggregate(data)[0] <= best + 1e-6


@pytest.mark.parametrize("seed", range(6))
def test_strong_cuts_do_not_change_the_answer(seed):
    """9か所の町で、強い式があってもなくても、最初の解を渡しても渡さなくても、答えが同じ。"""
    data = city(random.Random(seed), 3, 3, 2)
    found = solve(data)
    assert found.status == "最適"
    assert solve(data, strong=False).empty_m == found.empty_m
    assert solve(data, start=False).empty_m == found.empty_m


@pytest.mark.parametrize("seed", range(40))
def test_feasible_exactly_when_the_loads_can_be_packed(seed):
    """集めきれるかどうかと、対応の最小の量が、割り当ての全列挙と一致する。"""
    data = tiny(random.Random(1000 + seed))
    data = replace(data, capacity=max(data.capacity - 2, 3))
    kg = [data.roads[e].kg for e in data.jobs]

    def loads(trucks):
        for owner in product(range(trucks), repeat=len(kg)):
            yield [sum(q for q, k in zip(kg, owner, strict=True) if k == t) for t in range(trucks)]

    top = min(max(v) for v in loads(data.trucks))
    assert (pack(data)[0] == "最適") == (top <= data.capacity)
    if top <= data.capacity:
        return
    report = diagnose(data)
    assert report.needs["大きい車にする"] == top - data.capacity
    # 後日に回す量は、「集めない」という車を1台足して数える。
    left = min(v[-1] for v in loads(data.trucks + 1) if max(v[:-1]) <= data.capacity)
    assert report.needs["後日に回す"] == left
    more = report.needs["車を増やす"]
    if max(kg) > data.capacity:
        assert more is None
    else:
        assert any(max(v) <= data.capacity for v in loads(data.trucks + more))
        assert not any(max(v) <= data.capacity for v in loads(data.trucks + more - 1))


def test_exact_capacity_is_allowed():
    """積載量ちょうどは認め、1kgでも足りないと集めきれない。"""
    data = read_data()
    top = pack(data, goal="capacity")[1]
    assert solve(replace(data, capacity=top)).status == "最適"
    assert solve(replace(data, capacity=top - 1)).status == "実行不能"


def test_one_big_truck_is_one_vehicle_problem():
    """1台で積みきれるなら、車を増やしても空走行は減らない。"""
    data = replace(read_data(), capacity=9000)
    alone = solve(replace(data, trucks=1)).empty_m
    assert solve(replace(data, trucks=2)).empty_m == alone


@pytest.mark.parametrize("name", TROUBLES)
def test_diagnosis(name):
    """集めきれない条件では、原因と、少なくとも一つの対応を返す。"""
    data = TROUBLES[name](read_data())
    assert pack(data)[0] == "実行不能"
    report = diagnose(data)
    assert report.causes and set(report.needs) == set(RELAX)
    bigger = replace(data, capacity=data.capacity + report.needs["大きい車にする"])
    assert pack(bigger)[0] == "最適"


def test_base_case():
    """基本条件の解が要望を守り、今のやり方以下になる。"""
    data = read_data()
    found, hand = solve(data), by_hand(data)
    plan = [route(data, *p) for p in found.plans]
    empty, loads, problems = audit(data, plan)
    assert not problems and empty == found.empty_m and max(loads) <= data.capacity
    assert not audit(data, hand)[2] and empty <= audit(data, hand)[0]
    assert fewest(data) == data.trucks


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, places=(d.places[0], *d.places[:-1])),
        lambda d: replace(d, depot=99),
        lambda d: replace(d, roads=(replace(d.roads[0], a=99),)),
        lambda d: replace(d, roads=(replace(d.roads[0], meters=0),)),
        lambda d: replace(d, roads=(replace(d.roads[0], kg=-1),)),
        lambda d: replace(d, roads=d.roads[1:2]),
        lambda d: replace(d, trucks=0),
        lambda d: replace(scaled(d, 1), capacity=0),
        lambda d: replace(d, drive_kmh=0),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
