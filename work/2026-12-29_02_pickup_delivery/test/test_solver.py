"""積み降ろしの求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import combinations

import pytest

from src.diagnose import diagnose, later
from src.evaluate import TROUBLES, careful, random_day
from src.solver import (
    RELAX,
    RULES,
    Data,
    Job,
    audit,
    check,
    empty_minutes,
    list_routes,
    read_data,
    solve,
    timeline,
)


def small():
    """問題設定の小例。A は甲→丙の6枚、B は甲→乙の4枚、C は乙→丙の4枚。"""
    places = (("車庫", 0, 0), ("甲", 0, 0), ("乙", 0, 0), ("丙", 0, 0))
    jobs = (
        Job("A", 1, 3, 6, 10, 0, 1000),
        Job("B", 1, 2, 4, 10, 0, 1000),
        Job("C", 2, 3, 4, 10, 0, 1000),
    )
    travel = ((0, 20, 25, 20), (20, 0, 20, 40), (25, 20, 0, 20), (20, 40, 20, 0))
    return Data(places, jobs, travel, 10, 3, 3, 0, 1000, 18000, 60)


def orders(jobs):
    """荷物の組を、積む前に降ろさない全ての順に並べる。"""

    def extend(stops, waiting, on):
        if not waiting and not on:
            yield stops
        for k in waiting:
            yield from extend((*stops, k), waiting - {k}, on | {k})
        for k in on:
            yield from extend((*stops, -k), waiting, on - {k})

    yield from extend((), frozenset(jobs), frozenset())


def obeys(data, stops, rule):
    """積み方の決まりを、積荷の並びから確かめる。"""
    loads = [data.jobs[k - 1].load for k in stops if k > 0]
    if rule == RULES[1]:
        return sum(loads) <= data.capacity
    if rule == RULES[2]:
        return all(a == -b for a, b in zip(stops[::2], stops[1::2], strict=True))
    return True


def every(data, rule=RULES[0]):
    """荷物の分け方と作業の順を全部試して、最小の費用を返す。求解のモデルは使わない。"""
    ids, cost = range(1, len(data.jobs) + 1), {}
    for size in range(1, data.max_jobs + 1):
        for group in combinations(ids, size):
            for stops in orders(group):
                if not obeys(data, stops, rule):
                    continue
                rows, _, wrong = timeline(data, stops, data.start)
                if wrong:
                    continue
                moved = sum(r[4] - r[3] for r in rows if r[0] == "移動")
                value = data.truck_yen + data.minute_yen * moved
                key = frozenset(group)
                cost[key] = min(cost.get(key, value), value)

    def best(rest, trucks):
        if not rest:
            return 0
        if trucks == 0:
            return float("inf")
        first = min(rest)
        return min(
            (v + best(rest - g, trucks - 1) for g, v in cost.items() if first in g and g <= rest),
            default=float("inf"),
        )

    value = best(frozenset(ids), data.trucks)
    return None if value == float("inf") else value


def tiny(seed):
    """全列挙できる乱数の例。荷物は4個。"""
    rng = random.Random(seed)
    data = random_day(rng, 4, (2, 8), rng.randint(1, 3))
    # 三角不等式を満たさない移動時間も混ぜる。
    if seed % 3 == 0:
        size = range(len(data.places))
        travel = tuple(tuple(0 if i == j else rng.randint(5, 60) for j in size) for i in size)
        data = replace(data, travel=travel)
    return later(replace(data, max_jobs=rng.randint(2, 4)), rng.choice((0, 60)))


def test_small_example():
    """積み合わせると1台22,800円、しないと27,600円、合計で決めると2台で44,700円。"""
    data = small()
    costs = [solve(data, rule=rule).cost for rule in RULES]
    assert costs == [22800, 44700, 27600]
    assert solve(data).routes[0].travel == 80


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """乱数の例で、どの積み方の決まりでも、全列挙と一致する。"""
    data = tiny(seed)
    for rule in RULES:
        best, found = every(data, rule), solve(data, rule=rule)
        assert found.status == ("実行不能" if best is None else "最適")
        assert found.cost == best
        if best is not None:
            assert audit(data, found.routes) == (best, [])


def test_total_may_exceed_capacity():
    """途中で降ろすので、荷物の合計が積載量を超えるルートも回れる。"""
    data = read_data()
    loads = [sum(data.jobs[k - 1].load for k in v.jobs) for v in solve(data).routes]
    assert max(loads) > data.capacity


def test_exact_limits_are_allowed():
    """積載量、納期、車庫の時刻のちょうどは認め、1つでも超えると認めない。"""
    job = Job("A", 1, 2, 10, 10, 100, 130)
    data = replace(small(), jobs=(job,), start=80, end=165)

    def status(**changes):
        return solve(replace(data, jobs=(replace(job, **changes),))).status

    assert solve(data).status == "最適"
    assert status(load=11) == "実行不能"
    assert status(due=129) == "実行不能"
    assert solve(replace(data, end=164)).status == "実行不能"
    assert solve(replace(data, start=81)).status == "実行不能"


def test_timeline_finds_mistakes():
    """積む前に降ろす、降ろし忘れ、積みすぎを見つける。"""
    data = small()
    assert any("積む前" in p for p in timeline(data, (-1, 1), 0)[2])
    assert any("降ろしていない" in p for p in timeline(data, (1,), 0)[2])
    heavy = replace(data, capacity=9)
    assert any("積みすぎ" in p for p in timeline(heavy, (1, 2, -2, -1), 0)[2])


def test_departure_does_not_delay_return():
    """最初の荷物に合わせて遅く出ても、戻る時刻は変わらない。"""
    data = read_data()
    for v in list_routes(data):
        assert v.depart >= data.start
        assert timeline(data, v.stops, data.start)[1] == v.back


@pytest.mark.parametrize("seed", range(15))
def test_relaxed_amounts_are_minimal(seed):
    """対応の量は、1つ少ないと運べない。"""
    data = replace(tiny(seed), trucks=1)
    if every(data) is not None:
        return
    needs = diagnose(data).needs
    if (rent := needs[RELAX[0]]) is not None:
        assert every(replace(data, trucks=1 + rent)) is not None
        assert every(replace(data, trucks=rent)) is None
    if (delay := needs[RELAX[2]]) is not None:
        assert every(later(data, delay)) is not None
        assert every(later(data, delay - 1)) is None
    skip = needs[RELAX[1]]

    def possible(count):
        keep = combinations(data.jobs, len(data.jobs) - count)
        return any(not jobs or every(replace(data, jobs=jobs)) is not None for jobs in keep)

    assert possible(skip) and not possible(skip - 1)


@pytest.mark.parametrize("name", list(TROUBLES))
def test_troubles_have_answers(name):
    """運べない条件では、原因と、少なくとも一つの対応を返す。"""
    data = TROUBLES[name](read_data())
    assert solve(data).status == "実行不能"
    report = diagnose(data)
    assert report.causes and any(v is not None for v in report.needs.values())


def test_base_case():
    """基本条件の解が要望を守り、積み合わせない案より安い。"""
    data = read_data()
    found, old = solve(data), solve(data, rule=RULES[2])
    assert (found.cost, len(found.routes)) == (89880, 3)
    assert (old.cost, len(old.routes)) == (98160, 3)
    for v in (found, old):
        assert audit(data, v.routes) == (v.cost, [])
    assert empty_minutes(data, found.routes) < empty_minutes(data, old.routes)


def test_careful_plan_is_feasible():
    """余裕を見て作った計画は、元の時間でも条件を守る。"""
    data = read_data()
    assert not audit(data, careful(data, 1.1))[1]


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, jobs=()),
        lambda d: replace(d, jobs=(d.jobs[0], d.jobs[0])),
        lambda d: replace(d, travel=d.travel[:-1]),
        lambda d: replace(d, travel=tuple(tuple(0 for _ in row) for row in d.travel)),
        lambda d: replace(d, jobs=(replace(d.jobs[0], load=0),)),
        lambda d: replace(d, jobs=(replace(d.jobs[0], load=2.5),)),
        lambda d: replace(d, jobs=(replace(d.jobs[0], dest=d.jobs[0].origin),)),
        lambda d: replace(d, jobs=(replace(d.jobs[0], origin=0),)),
        lambda d: replace(d, jobs=(replace(d.jobs[0], due=0),)),
        lambda d: replace(d, trucks=-1),
        lambda d: replace(d, end=d.start),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
