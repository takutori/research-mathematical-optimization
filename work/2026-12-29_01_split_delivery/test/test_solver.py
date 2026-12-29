"""分割配送の求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from functools import cache
from itertools import combinations, permutations, product

import pytest

from src.diagnose import diagnose
from src.evaluate import TROUBLES, fits, random_day, spare_visits
from src.solver import (
    RELAX,
    Customer,
    Data,
    audit,
    by_hand,
    check,
    distance,
    list_routes,
    read_data,
    route_of,
    share,
    solve,
    visits_of,
)


def small():
    """問題設定の小例。A、B、C とも6枚。"""
    customers = tuple(Customer(n, 0, 0, 6, 2) for n in "ABC")
    travel = ((0, 20, 20, 20), (20, 0, 30, 15), (20, 30, 0, 15), (20, 15, 15, 0))
    return Data((0, 0), customers, travel, 10, 3, 3, 2, 20000, 60, 1500)


def every(data):
    """トラックを1台ずつ、積み方を全部試して、最小の費用を返す。求解のモデルは使わない。"""
    size, loads = len(data.customers), []
    for count in range(1, min(data.max_stops, size) + 1):
        for group in combinations(range(size), count):
            travel = min(distance(data, [i + 1 for i in o]) for o in permutations(group))
            cost = data.truck_yen + data.minute_yen * travel + data.visit_yen * count
            for drops in product(range(data.min_drop, data.capacity + 1), repeat=count):
                if sum(drops) <= data.capacity:
                    full = [0] * size
                    for i, n in zip(group, drops, strict=True):
                        full[i] = n
                    loads.append((tuple(full), cost))

    @cache
    def best(rest, visits, trucks):
        """残りの枚数、残りの荷受け回数、残りの台数から、最小の費用を求める。"""
        if not any(rest):
            return 0
        if trucks == 0:
            return float("inf")
        first = next(i for i, n in enumerate(rest) if n)
        found = float("inf")
        for drops, cost in loads:
            # 残っている最初の届け先に寄るトラックから決めても、答えは変わらない。
            if not drops[first]:
                continue
            if all(n <= r and (not n or v) for n, r, v in zip(drops, rest, visits, strict=True)):
                after = tuple(r - n for r, n in zip(rest, drops, strict=True))
                left = tuple(v - (n > 0) for v, n in zip(visits, drops, strict=True))
                found = min(found, cost + best(after, left, trucks - 1))
        return found

    value = best(
        tuple(c.demand for c in data.customers),
        tuple(c.max_visits for c in data.customers),
        data.trucks,
    )
    return None if value == float("inf") else value


def tiny(seed):
    """全列挙できる乱数の例。届け先は3件、積載量は5枚。"""
    rng = random.Random(seed)
    base = random_day(rng, [rng.randint(1, 7) for _ in range(3)])
    data = replace(
        base,
        capacity=5,
        trucks=rng.randint(2, 5),
        min_drop=rng.randint(1, 2),
        visit_yen=rng.choice((0, 1500, 12000)),
        max_stops=rng.randint(2, 3),
    )
    customers = tuple(replace(c, max_visits=rng.randint(1, 3)) for c in data.customers)
    return replace(data, customers=customers)


def test_small_example():
    """分けないと3台で71,700円、分けると2台で52,600円。"""
    data = small()
    alone, found = by_hand(data), solve(data)
    assert (audit(data, alone), len(alone)) == ((71700, []), 3)
    assert (found.cost, len(found.trucks)) == (52600, 2)
    assert audit(data, found.trucks) == (52600, [])


@pytest.mark.parametrize("seed", range(60))
def test_matches_enumeration(seed):
    """乱数の例で、全列挙と一致する。下限の式がなくても同じ。"""
    data = tiny(seed)
    best = every(data)
    for strong in (True, False):
        found = solve(data, strong=strong)
        assert found.status == ("実行不能" if best is None else "最適")
        assert found.cost == best
        if best is not None:
            assert audit(data, found.trucks) == (best, [])


@pytest.mark.parametrize("seed", range(200))
def test_share_always_works(seed):
    """同じルートの台数分にまとめた枚数は、式を満たせば必ず1台ずつに分けられる。"""
    rng, data = random.Random(seed), small()
    count, stops = rng.randint(1, 4), rng.randint(1, 3)
    room = count * (data.capacity - data.min_drop * stops)
    amounts = [data.min_drop * count] * stops
    for _ in range(rng.randint(0, room)):
        amounts[rng.randrange(stops)] += 1
    route = route_of(data, tuple(range(1, stops + 1)))
    trucks = share(data, route, count, amounts)
    assert len(trucks) == count
    assert all(sum(t.drops) <= data.capacity for t in trucks)
    assert all(n >= data.min_drop for t in trucks for n in t.drops)
    assert [sum(t.drops[k] for t in trucks) for k in range(stops)] == amounts


def test_same_route_twice():
    """積載量の2倍の注文は、同じルートを2台が走る。"""
    data = small()
    data = replace(data, customers=(replace(data.customers[0], demand=20), *data.customers[1:]))
    found = solve(replace(data, trucks=4))
    assert sum(t.route.order == (1,) for t in found.trucks) == 2
    assert visits_of(found.trucks)[1] == 2


def test_overfull_routes_are_kept():
    """枚数の合計が積載量を超えるルートも書き出す。"""
    assert (1, 2) in {tuple(sorted(v.order)) for v in list_routes(small())}
    assert len(list_routes(read_data())) == 11 + 55 + 165


def test_exact_limits_are_allowed():
    """積載量、荷受けの回数、最低の枚数のちょうどは認め、1つでも超えると認めない。"""
    customers = (Customer("A", 0, 0, 20, 2),)
    data = Data((0, 0), customers, ((0, 9), (9, 0)), 10, 2, 3, 2, 20000, 60, 1500)

    def status(**changes):
        return solve(replace(data, customers=(replace(customers[0], **changes),))).status

    assert solve(data).status == "最適"
    assert status(demand=21) == "実行不能"
    assert status(max_visits=1) == "実行不能"
    assert status(demand=2, max_visits=1) == "最適"
    assert status(demand=1, max_visits=1) == "実行不能"
    assert solve(replace(data, trucks=1)).status == "実行不能"


@pytest.mark.parametrize("seed", range(30))
def test_relaxed_amounts_are_minimal(seed):
    """借りる台数は、1台少ないと運べない。翌日に回す枚数は、全列挙と一致する。"""
    data = tiny(seed)
    if every(data) is not None:
        data = replace(data, trucks=1)
    if every(data) is not None:
        return
    needs = diagnose(data).needs
    if (rent := needs[RELAX[0]]) is not None:
        assert every(replace(data, trucks=data.trucks + rent)) is not None
        assert every(replace(data, trucks=data.trucks + rent - 1)) is None
    ranges = [range(c.demand + 1) for c in data.customers]
    amounts = [
        sum(left)
        for left in product(*ranges)
        if every_part(data, [c.demand - n for c, n in zip(data.customers, left, strict=True)])
    ]
    assert needs[RELAX[2]] == min(amounts)


def every_part(data, demands):
    """demands の枚数だけなら運べるか。0枚の届け先には寄らない。"""
    keep = [i for i, n in enumerate(demands) if n]
    if not keep:
        return True
    customers = tuple(replace(data.customers[i], demand=demands[i]) for i in keep)
    points = [0, *(i + 1 for i in keep)]
    travel = tuple(tuple(data.travel[a][b] for b in points) for a in points)
    return every(replace(data, customers=customers, travel=travel)) is not None


@pytest.mark.parametrize("name", list(TROUBLES))
def test_troubles_have_answers(name):
    """運べない条件では、原因と、少なくとも一つの対応を返す。"""
    data = TROUBLES[name](read_data())
    assert solve(data).status == "実行不能"
    report = diagnose(data)
    assert report.causes and any(v is not None for v in report.needs.values())


def test_fits():
    """空きの分までは、同じ行き先のまま増やせる。"""
    data = small()
    trucks = solve(data).trucks
    assert fits(data, trucks, (6, 6, 8))
    assert not fits(data, trucks, (6, 6, 9))


def test_base_case():
    """基本条件の解が要望を守り、今のやり方より2台少ない。"""
    data = read_data()
    found, hand = solve(data), by_hand(data)
    assert audit(data, found.trucks) == (241800, [])
    assert audit(data, hand) == (279220, [])
    assert (len(found.trucks), len(hand)) == (9, 11)


@pytest.mark.parametrize("seed", range(20))
def test_never_worse_than_by_hand(seed):
    """今のやり方も条件を守る計画なので、提案の費用がそれを超えることはない。"""
    rng = random.Random(seed)
    data = random_day(rng, [rng.randint(2, 23) for _ in range(6)])
    hand = by_hand(data)
    cost, problems = audit(data, hand)
    assert not problems
    assert solve(data).cost <= cost


def test_no_split_is_not_better():
    """余分に分けるのを禁じると、費用は下がらない。"""
    data = read_data()
    assert solve(spare_visits(data, 0)).cost >= solve(spare_visits(data, 1)).cost


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, customers=()),
        lambda d: replace(d, customers=(d.customers[0], *d.customers[:-1])),
        lambda d: replace(d, travel=d.travel[:-1]),
        lambda d: replace(d, travel=tuple(tuple(0 for _ in row) for row in d.travel)),
        lambda d: replace(d, customers=(replace(d.customers[0], demand=0), *d.customers[1:])),
        lambda d: replace(d, customers=(replace(d.customers[0], demand=2.5), *d.customers[1:])),
        lambda d: replace(d, customers=(replace(d.customers[0], max_visits=0), *d.customers[1:])),
        lambda d: replace(d, min_drop=0),
        lambda d: replace(d, min_drop=11),
        lambda d: replace(d, trucks=-1),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
