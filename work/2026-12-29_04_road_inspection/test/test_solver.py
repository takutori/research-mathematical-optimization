"""道路点検の求解を、全列挙・マッチング・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import product

import pytest

from src.diagnose import diagnose
from src.evaluate import FREE, TROUBLES, choose, city, grow
from src.solver import (
    RELAX,
    Data,
    Road,
    all_roads,
    audit,
    by_hand,
    check,
    islands,
    postman,
    read_data,
    route,
    solve,
)


def small(need=(0, 1, 2, 3, 4)):
    """問題設定の小例。四角形 1-2-3-4 と対角線 2-4。長さは km を m に直した値。"""
    ends = ((0, 1, 3000), (1, 2, 4000), (2, 3, 3000), (3, 0, 4000), (1, 3, 5000))
    places = (("1", 0, 0), ("2", 3, 0), ("3", 3, 4), ("4", 0, 4))
    roads = tuple(Road(a, b, m, e in need) for e, (a, b, m) in enumerate(ends))
    return Data(places, roads, 0, 30, 15, FREE)


def tiny(rng):
    """場所5か所、道7本の乱数の例。長さは小さい整数で、同点が多い。"""
    ends = [(i, rng.randrange(i)) for i in range(1, 5)]
    rest = [(a, b) for a in range(5) for b in range(a) if (a, b) not in ends]
    ends += rng.sample(rest, 3)
    places = tuple((str(i), 0, 0) for i in range(5))
    roads = tuple(Road(a, b, rng.randint(1, 6), rng.random() < 0.5) for a, b in ends)
    return Data(places, roads, 0, 30, 15, FREE)


def every(data, inspected):
    """余分に走る回数を0〜2ですべて試し、1本の順路で回れるものの、最小の距離を返す。"""
    best = None
    for times in product(range(3), repeat=len(data.roads)):
        extra_m = sum(r.meters * k for r, k in zip(data.roads, times, strict=True))
        if best is not None and extra_m >= best:
            continue
        degree = [0] * len(data.places)
        for e, r in enumerate(data.roads):
            for i in (r.a, r.b):
                degree[i] += times[e] + (e in inspected)
        used = [e for e, k in enumerate(times) if k or e in inspected]
        if all(d % 2 == 0 for d in degree) and not islands(data, used):
            best = extra_m
    return best


def needed(data):
    """点検する道の番号。"""
    return [e for e, r in enumerate(data.roads) if r.inspect]


def test_small_example():
    """全部の道なら対角線をもう1回、離れた2本だけなら向かい合う辺を通る。"""
    full = solve(small())
    assert (full.extra, full.extra_m) == ({4: 1}, 5000)
    part = solve(small((1, 3)))
    assert (part.extra, part.extra_m) == ({0: 1, 2: 1}, 6000)
    lone = solve(small((1,)))
    assert lone.extra_m == 10000 and lone.minutes == pytest.approx(16 + 20)


@pytest.mark.parametrize("seed", range(60))
def test_matches_enumeration(seed):
    """乱数の小例で、全列挙と一致する。強い式がなくても同じ。"""
    data = tiny(random.Random(seed))
    best = every(data, needed(data))
    for strong in (True, False):
        found = solve(data, strong=strong)
        legs = route(data, found.inspected, found.extra)
        assert found.status == "最適" and found.extra_m == best
        assert audit(data, legs)[::2] == (best, [])


@pytest.mark.parametrize("side", [5, 6, 7, 8])
@pytest.mark.parametrize("percent", [15, 25, 40])
@pytest.mark.parametrize("seed", range(3))
def test_strong_cuts_do_not_change_the_answer(side, percent, seed):
    """大きめの道路網で、途中で足す強い式があってもなくても、答えが同じ。"""
    rng = random.Random(f"{side}-{percent}-{seed}")
    base = city(rng, side)
    count = round(len(base.roads) * percent / 100)
    data = choose(base, set(rng.sample(range(len(base.roads)), count)))
    found, plain = solve(data), solve(data, strong=False)
    assert found.status == plain.status == "最適" and found.extra_m == plain.extra_m


@pytest.mark.parametrize("seed", range(20))
def test_postponed_roads_match_enumeration(seed):
    """別の日に回す本数の最小値と、そのときの距離が、全列挙と一致する。"""
    rng = random.Random(seed)
    data = tiny(rng)
    data = replace(data, limit=round(solve(data).minutes * rng.uniform(0.2, 0.9), 4))
    need, answers = needed(data), []
    for kept in product((0, 1), repeat=len(need)):
        done = [e for e, k in zip(need, kept, strict=True) if k]
        extra_m = every(data, done)
        if data.minutes(sum(data.roads[e].meters for e in done), extra_m) <= data.limit:
            answers.append((len(need) - len(done), extra_m))
    found = solve(data, relax="別の日に回す")
    assert (found.amount, found.extra_m) == min(answers)


@pytest.mark.parametrize("seed", range(30))
def test_equals_matching_when_every_road_is_needed(seed):
    """全部の道を点検するなら、奇数の点のマッチングと一致する。"""
    data = city(random.Random(seed), 5)
    data = all_roads(data, FREE)
    extra = postman(data)
    assert solve(data).extra_m == sum(data.roads[e].meters * k for e, k in extra.items())
    assert not audit(data, route(data, needed(data), extra))[2]


@pytest.mark.parametrize("seed", range(30))
def test_equals_matching_when_needed_roads_are_connected(seed):
    """一部の道だけでも、つながっていて事務所に触れていれば、マッチングと一致する。"""
    rng = random.Random(seed)
    base = city(rng, 5)
    data = choose(base, grow(rng, base, rng.randint(3, 25)))
    extra = postman(data)
    assert solve(data).extra_m == sum(data.roads[e].meters * k for e, k in extra.items())


def test_matching_is_not_enough_when_separated():
    """離れているときは、偶奇だけをそろえた答えが、本当の答えより短くなる。"""
    data = read_data()
    assert postman(data) is None
    assert islands(data, needed(data))
    # 四角形の道と、離れた所の三角形。偶数の点ばかりなので、偶奇の条件だけなら余分は0。
    ends = [(0, 1), (1, 2), (2, 0), (3, 4), (4, 5), (5, 3), (2, 3)]
    roads = tuple(Road(a, b, 1000, e < 6) for e, (a, b) in enumerate(ends))
    apart = Data(tuple((str(i), 0, 0) for i in range(6)), roads, 0, 30, 15, FREE)
    assert solve(apart).extra == {6: 2}


def test_no_road_to_inspect():
    """点検する道がなければ、事務所を出ない。"""
    found = solve(small(()))
    assert found.extra == {} and route(small(()), (), {}) == []


def test_exact_limit_is_allowed():
    """上限ちょうどは認め、わずかに短いと、足りない分を返す。"""
    data = read_data()
    minutes = solve(data).minutes
    assert solve(replace(data, limit=minutes)).status == "最適"
    short = replace(data, limit=minutes - 0.5)
    assert solve(short).status == "実行不能"
    assert solve(short, relax="時間を延ばす").amount == pytest.approx(0.5)


@pytest.mark.parametrize("name", TROUBLES)
def test_diagnosis(name):
    """点検しきれない条件では原因を返し、対応の量をかければ計画が立つ。"""
    data = TROUBLES[name](read_data())
    if solve(data).status == "最適":
        return
    report = diagnose(data)
    assert report.causes and set(report.needs) == set(RELAX)
    later = report.needs["別の日に回す"]
    kept = choose(data, set(later.inspected))
    assert not audit(kept, route(kept, later.inspected, later.extra))[2]
    longer = report.needs["時間を延ばす"]
    if longer.status == "最適":
        assert solve(replace(data, limit=data.limit + longer.amount)).status == "最適"


@pytest.mark.parametrize("change", [lambda d: d, all_roads])
def test_base_cases(change):
    """基本条件の解が要望を守り、今のやり方以下になる。"""
    data = change(read_data())
    found = solve(data)
    extra, minutes, problems = audit(data, route(data, found.inspected, found.extra))
    assert not problems and extra == found.extra_m and minutes == pytest.approx(found.minutes)
    assert extra <= audit(data, by_hand(data))[0]


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, places=(d.places[0], *d.places[:-1])),
        lambda d: replace(d, office=99),
        lambda d: replace(d, roads=()),
        lambda d: replace(d, roads=(replace(d.roads[0], a=99),)),
        lambda d: replace(d, roads=(replace(d.roads[0], meters=0),)),
        lambda d: replace(d, drive_kmh=0),
        lambda d: replace(d, limit=-1),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
