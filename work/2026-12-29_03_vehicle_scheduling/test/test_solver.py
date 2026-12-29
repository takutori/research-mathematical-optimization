"""運行計画の求解を、全列挙・手計算・Dilworth の定理と照合する。"""

import random
from dataclasses import replace
from itertools import combinations, permutations

import pytest

from src.diagnose import diagnose
from src.evaluate import TROUBLES, late_rate, one_kind, random_day
from src.solver import (
    RELAX,
    Bus,
    Data,
    Trip,
    apart,
    audit,
    by_hand,
    check,
    follows,
    is_order,
    most_at_once,
    read_data,
    solve,
)


def small():
    """問題設定の小例。駅と空港の間の4便。"""
    places = (("車庫", 0, 0), ("駅", 0, 0), ("空港", 0, 0))
    trips = (
        Trip("A", 1, 2, 480, 540, False),
        Trip("B", 1, 2, 540, 600, False),
        Trip("C", 2, 1, 600, 660, False),
        Trip("D", 1, 2, 680, 740, False),
    )
    return Data(places, trips, ((0, 20, 40), (20, 0, 50), (40, 50, 0)), (4, 0), 10)


def every(data):
    """便を順に、どのバスに乗せるかを全部試して、(台数, 空車の移動) の最小を返す。"""
    order, best = sorted(data.ids, key=lambda i: data.trips[i].start), [None]

    def place(k, buses):
        if k == len(order):
            empty, wrong = audit(data, buses)
            if not wrong and (best[0] is None or (len(buses), empty) < best[0]):
                best[0] = (len(buses), empty)
            return
        i = order[k]
        for n, bus in enumerate(buses):
            if follows(data, bus.trips[-1], i) and not (data.trips[i].large and bus.kind):
                place(k + 1, [*buses[:n], Bus(bus.kind, (*bus.trips, i)), *buses[n + 1 :]])
        for h in (0, 1):
            if sum(b.kind == h for b in buses) < data.fleet[h] and not (data.trips[i].large and h):
                place(k + 1, [*buses, Bus(h, (i,))])

    place(0, [])
    return best[0]


def tiny(seed, count=6):
    """全列挙できる乱数の例。"""
    rng = random.Random(seed)
    return random_day(rng, count, (rng.randint(1, 4), rng.randint(0, 3)))


def test_small_example():
    """同時に走る便は1本ずつなのに、2台要る。空車の移動は120分。"""
    data = small()
    found = solve(data)
    assert most_at_once(data) == 1
    assert (len(found.buses), found.empty) == (2, 120)
    assert len(apart(data)) == 2
    assert {b.trips for b in found.buses} == {(0, 2, 3), (1,)}


@pytest.mark.parametrize("seed", range(60))
def test_matches_enumeration(seed):
    """台数と空車の移動が、全列挙と一致する。"""
    data = tiny(seed)
    best, found = every(data), solve(data)
    assert found.status == ("実行不能" if best is None else "最適")
    if best is not None:
        assert (len(found.buses), found.empty) == best
        assert audit(data, found.buses) == (found.empty, [])


@pytest.mark.parametrize("seed", range(100))
def test_dilworth(seed):
    """前提を満たせば、最小の台数は、どの2つも同じバスではできない便の最大の数と一致する。"""
    data = one_kind(random_day(random.Random(seed), 5 + seed % 20))
    assert is_order(data)
    proof = apart(data)
    assert all(not follows(data, i, j) for i, j in permutations(proof, 2))
    found = solve(data)
    assert len(found.buses) == len(proof)
    # 車種が1つなら、整数の条件を外しても、台数も空車の移動も同じになる。
    assert found.bus_bound == pytest.approx(len(found.buses))
    assert found.empty_bound == pytest.approx(found.empty)


def test_integers_matter_with_two_kinds():
    """車種が2つで台数に上限があると、整数の条件を外した値が、小さくなることがある。"""
    rng = random.Random(2462)
    data = replace(random_day(rng, rng.randint(8, 22)), fleet=(2, 2))
    found = solve(data)
    assert (len(found.buses), found.empty) == every(data)
    assert found.empty_bound == pytest.approx(289.5)
    assert found.empty == 316


@pytest.mark.parametrize("seed", range(20))
def test_apart_is_largest(seed):
    """選んだ便の数が、全部の組を調べた最大と一致する。"""
    data = tiny(seed, 9)
    most = max(
        size
        for size in range(1, 10)
        for group in combinations(data.ids, size)
        if not any(follows(data, i, j) for i, j in permutations(group, 2))
    )
    assert len(apart(data)) == most


def test_dilworth_needs_triangle_inequality():
    """三角不等式が崩れると、続けてできない2便を含んでいても、1台で足りることがある。"""
    places = (("車庫", 0, 0), ("甲", 0, 0), ("乙", 0, 0), ("丙", 0, 0))
    far = 200
    travel = ((0, 10, 10, 10), (10, 0, 10, far), (10, 10, 0, 10), (10, far, 10, 0))
    trips = (
        Trip("A", 1, 1, 480, 490, False),
        Trip("B", 2, 2, 500, 510, False),
        Trip("C", 3, 3, 520, 530, False),
    )
    data = Data(places, trips, travel, (3, 0), 0)
    assert not is_order(data)
    assert not follows(data, 0, 2) and not follows(data, 2, 0)
    assert len(solve(data).buses) == 1


def test_dilworth_needs_long_enough_trips():
    """空車の移動より速い便があると、三角不等式があっても、同じことが起きる。"""
    places = (("車庫", 0, 0), ("甲", 0, 0), ("乙", 0, 0))
    travel = ((0, 30, 30), (30, 0, 60), (30, 60, 0))
    trips = (
        Trip("A", 1, 1, 480, 490, False),
        Trip("B", 1, 2, 490, 500, False),
        Trip("C", 2, 2, 500, 510, False),
    )
    data = Data(places, trips, travel, (3, 0), 0)
    assert not is_order(data)
    assert not follows(data, 0, 2)
    assert len(solve(data).buses) == 1


def test_exact_time_is_allowed():
    """次の便にちょうど間に合うなら続けられ、1分でも足りなければ続けられない。"""
    data = small()
    late = replace(data.trips[2], start=550, end=610)
    data = replace(data, trips=(data.trips[0], late))
    assert follows(data, 0, 1)
    assert len(solve(data).buses) == 1
    data = replace(data, trips=(data.trips[0], replace(late, start=549)))
    assert not follows(data, 0, 1)
    assert len(solve(data).buses) == 2


def test_medium_bus_cannot_take_large_trip():
    """大型が要る便は、中型では走れない。"""
    data = replace(small(), trips=(replace(small().trips[0], large=True),))
    assert solve(replace(data, fleet=(0, 5))).status == "実行不能"
    assert solve(replace(data, fleet=(1, 0))).status == "最適"
    assert audit(replace(data, fleet=(0, 1)), (Bus(1, (0,)),))[1]


@pytest.mark.parametrize("seed", range(20))
def test_relaxed_amounts_are_minimal(seed):
    """対応の量は、1つ少ないと走らせられない。"""
    data = replace(tiny(seed), fleet=(1, 0))
    if every(data) is not None:
        return
    needs = diagnose(data).needs
    rent, skip, cut = (needs[name] for name in RELAX)

    def fleets(count):
        return any(
            every(replace(data, fleet=(1 + a, count - a))) is not None for a in range(count + 1)
        )

    assert fleets(rent) and not fleets(rent - 1)

    def without(count):
        keep = combinations(data.trips, len(data.trips) - count)
        return any(not trips or every(replace(data, trips=trips)) is not None for trips in keep)

    assert without(skip) and not without(skip - 1)
    if cut is not None:
        assert every(replace(data, ready=data.ready - cut)) is not None
        assert every(replace(data, ready=data.ready - cut + 1)) is None


@pytest.mark.parametrize("name", list(TROUBLES))
def test_troubles_have_answers(name):
    """走らせられない条件では、原因と、少なくとも一つの対応を返す。"""
    data = TROUBLES[name](read_data())
    assert solve(data).status == "実行不能"
    report = diagnose(data)
    assert report.causes and any(v is not None for v in report.needs.values())


def test_base_case():
    """基本条件の解が要望を守り、台数がこれ以上減らせない数と一致する。"""
    data = read_data()
    found, hand = solve(data), by_hand(data)
    assert is_order(data)
    assert (len(found.buses), found.empty) == (5, 367)
    assert audit(data, found.buses) == (367, [])
    assert (len(hand), audit(data, hand)) == (6, (482, []))
    assert (len(apart(data)), most_at_once(data)) == (5, 4)


def test_more_buses_never_hurt():
    """台数を増やしてよいほど、空車の移動は同じか短い。"""
    data = read_data()
    empty = [solve(data, extra=k).empty for k in range(4)]
    assert empty == sorted(empty, reverse=True)


def test_no_delay_no_lateness():
    """便が遅れなければ、次の便も遅れない。"""
    data = read_data()
    assert late_rate(data, solve(data).buses, 0, 10) == 0


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, trips=()),
        lambda d: replace(d, trips=(d.trips[0], d.trips[0])),
        lambda d: replace(d, travel=d.travel[:-1]),
        lambda d: replace(d, travel=tuple(tuple(0 for _ in row) for row in d.travel)),
        lambda d: replace(d, trips=(replace(d.trips[0], end=d.trips[0].start),)),
        lambda d: replace(d, trips=(replace(d.trips[0], origin=0),)),
        lambda d: replace(d, fleet=(-1, 3)),
        lambda d: replace(d, ready=-1),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
