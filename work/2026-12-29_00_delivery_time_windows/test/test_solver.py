"""配送計画の求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import permutations

import pytest

from src.diagnose import DELAY, diagnose, later, trucks_needed
from src.evaluate import TROUBLES, no_window, no_work_limit, random_day
from src.solver import (
    RELAX,
    Data,
    Depot,
    Store,
    audit,
    by_hand,
    check,
    distance,
    leave_time,
    list_routes,
    read_data,
    solve,
    timeline,
)


def small():
    """問題設定の小例。番号は、北0、南1、A2、B3、C4、D5。"""
    depots = (Depot("北", 0, 0, 1), Depot("南", 0, 0, 1))
    stores = (
        Store("A", 0, 0, 6, 30, 360, 380),
        Store("B", 0, 0, 5, 30, 390, 450),
        Store("C", 0, 0, 4, 30, 360, 380),
        Store("D", 0, 0, 3, 30, 390, 450),
    )
    travel = (
        (0, 50, 20, 40, 20, 30),
        (50, 0, 40, 20, 30, 20),
        (20, 40, 0, 30, 10, 25),
        (40, 20, 30, 0, 25, 10),
        (20, 30, 10, 25, 0, 20),
        (30, 20, 25, 10, 20, 0),
    )
    return Data(depots, stores, travel, 10, 240, 780, 240, 4, 15000, 60)


def partitions(items):
    """集合の分け方を全部作る。"""
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for parts in partitions(rest):
        yield [[first], *parts]
        for k, part in enumerate(parts):
            yield [*parts[:k], [first, *part], *parts[k + 1 :]]


def every(data):
    """店の分け方、車庫、順番を全部試し、最小の費用を返す。ルートの書き出しは使わない。"""

    def cheapest(depot, group):
        costs = [
            distance(data, depot, order)
            for order in permutations(group)
            if leave_time(data, depot, order) is not None
        ]
        return data.truck_yen + data.minute_yen * min(costs) if costs else None

    memo = {}
    best = None
    for parts in partitions(list(data.store_ids)):
        plans = {(0,) * len(data.depots): 0}
        for group in parts:
            grown = {}
            for d, depot in enumerate(data.depots):
                key = (d, tuple(sorted(group)))
                if key not in memo:
                    memo[key] = cheapest(d, key[1])
                if memo[key] is None:
                    continue
                for used, cost in plans.items():
                    new = tuple(n + (k == d) for k, n in enumerate(used))
                    if new[d] <= depot.trucks:
                        grown[new] = min(grown.get(new, 10**9), cost + memo[key])
            plans = grown
        for cost in plans.values():
            best = cost if best is None else min(best, cost)
    return best


def test_small_example():
    """時間枠がなければ移動100分、あれば150分になる。"""
    loose, found = solve(no_window(small())), solve(small())
    assert (loose.cost, found.cost) == (36000, 39000)
    assert {(v.depot, v.order) for v in found.routes} == {(0, (2, 5)), (1, (4, 3))}
    assert audit(small(), found.routes) == (39000, [])


def tiny(seed, count=6):
    """全列挙できる乱数の例。車庫ごとに1台か2台。"""
    data = random_day(random.Random(seed), count, trucks=(1, 2))
    return replace(data, work_limit=random.Random(seed).choice((150, 200, 240)))


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """店6件の乱数の例で、全列挙と一致する。"""
    data = tiny(seed)
    best, found = every(data), solve(data)
    assert found.cost == best
    assert found.status == ("実行不能" if best is None else "最適")
    if best is not None:
        assert audit(data, found.routes) == (best, [])
        assert found.bound <= best + 1e-6


@pytest.mark.parametrize("seed", range(20))
def test_detour_can_be_faster(seed):
    """三角不等式を満たさない移動時間の表でも、全列挙と一致する。"""
    rng = random.Random(seed)
    base = tiny(seed, 5)
    size = len(base.travel)
    travel = [
        [rng.choice((5, 10, 40, 80)) if i != j else 0 for j in range(size)] for i in range(size)
    ]
    data = replace(base, travel=tuple(map(tuple, travel)))
    assert solve(data).cost == every(data)


@pytest.mark.parametrize("seed", range(10))
def test_departure_gives_shortest_shift(seed):
    """書き出したルートの勤務は、出発の時刻を1分ずつ試した中で最も短い。"""
    data = random_day(random.Random(seed), 7)
    for v in list_routes(data)[::7]:
        spans = []
        for depart in range(data.start, data.end):
            back, problems = timeline(data, v.depot, v.order, depart)[1:]
            if not problems:
                spans.append(back - depart)
        assert v.back - v.depart == min(spans)
        assert timeline(data, v.depot, v.order, v.depart)[1] == v.back


def test_no_work_limit_only_adds_routes():
    """条件を足すと、回れるルートは減るだけ。"""
    data = read_data()

    def keys(d):
        return {(v.depot, frozenset(v.order)) for v in list_routes(d)}

    assert keys(data) <= keys(no_work_limit(data)) <= keys(no_work_limit(no_window(data)))


def one(**changes):
    """店が1件、車庫が1つだけの例。移動は30分、荷降ろしは20分。"""
    store = replace(Store("A", 0, 0, 10, 20, 300, 330), **changes)
    travel = ((0, 30), (30, 0))
    return Data((Depot("北", 0, 0, 1),), (store,), travel, 10, 240, 780, 80, 4, 15000, 60)


def test_exact_limits_are_allowed():
    """積載量、時間帯、勤務時間のちょうどは認め、1つでも超えると認めない。"""
    assert solve(one()).status == "最適"
    assert solve(one(demand=11)).status == "実行不能"
    assert solve(one(early=240, late=270)).status == "最適"
    assert solve(one(early=240, late=269)).status == "実行不能"
    assert solve(replace(one(), work_limit=79)).status == "実行不能"
    assert solve(replace(one(), end=350)).status == "最適"
    assert solve(replace(one(), end=349)).status == "実行不能"


@pytest.mark.parametrize("seed", range(12))
def test_relaxed_amounts_are_minimal(seed):
    """緩める量で納品でき、1つ少ないと納品できない。"""
    data = replace(tiny(seed), depots=tuple(replace(d, trucks=1) for d in tiny(seed).depots))
    if solve(data).status != "実行不能":
        pytest.skip("納品できる例")
    needs = diagnose(data).needs
    if (rent := needs[RELAX[0]]) is not None:

        def with_trucks(total):
            pairs = [(k, total - k) for k in range(total + 1)]
            return any(
                solve(
                    replace(
                        data,
                        depots=tuple(
                            replace(d, trucks=d.trucks + n)
                            for d, n in zip(data.depots, pair, strict=True)
                        ),
                    )
                ).status
                == "最適"
                for pair in pairs
            )

        assert with_trucks(rent) and not with_trucks(rent - 1)
    if (minutes := needs[DELAY]) is not None:
        assert solve(later(data, minutes)).status == "最適"
        assert solve(later(data, minutes - 1)).status == "実行不能"
    assert needs[RELAX[1]] >= 1


def test_packing_cause():
    """合計は足りても、積み合わせが悪くて入らない例を見分ける。"""
    data = replace(no_window(small()), depots=small().depots)
    data = replace(data, stores=tuple(replace(s, demand=6) for s in data.stores[:3]))
    keep = (0, 1, 2, 3, 4)
    data = replace(data, travel=tuple(tuple(data.travel[i][j] for j in keep) for i in keep))
    assert trucks_needed(data) == 3
    assert "積み合わせが悪く" in diagnose(data).causes[0]


@pytest.mark.parametrize("name", list(TROUBLES))
def test_troubles_have_answers(name):
    """納品できない条件では、原因と、少なくとも一つの対応を返す。"""
    data = TROUBLES[name](read_data())
    assert solve(data).status == "実行不能"
    report = diagnose(data)
    assert report.causes and any(v is not None for v in report.needs.values())


def test_base_case():
    """基本条件の解が要望を守り、今のやり方より安い。書き出しの本数も文書と合う。"""
    data = read_data()
    found, hand = solve(data), by_hand(data)
    assert audit(data, found.routes) == (found.cost, [])
    assert not audit(data, hand)[1]
    assert found.cost == 101760 < audit(data, hand)[0]
    assert found.candidates == 1279


def test_too_many_routes_is_reported():
    """ルートが多すぎるときは、解かずに知らせる。"""
    with pytest.raises(ValueError, match="ルートが"):
        solve(no_window(no_work_limit(replace(read_data(), capacity=30))))


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, stores=()),
        lambda d: replace(d, stores=(d.stores[0], *d.stores[:-1])),
        lambda d: replace(d, travel=d.travel[:-1]),
        lambda d: replace(d, travel=tuple(tuple(0 for _ in row) for row in d.travel)),
        lambda d: replace(d, stores=(replace(d.stores[0], demand=0), *d.stores[1:])),
        lambda d: replace(d, stores=(replace(d.stores[0], demand=2.5), *d.stores[1:])),
        lambda d: replace(d, stores=(replace(d.stores[0], late=0), *d.stores[1:])),
        lambda d: replace(d, depots=(replace(d.depots[0], trucks=-1), d.depots[1])),
        lambda d: replace(d, end=d.start),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
