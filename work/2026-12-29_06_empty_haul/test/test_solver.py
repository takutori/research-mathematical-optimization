"""空輸送の求解を、全列挙・最小費用流・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import permutations, product

import pytest

from src.diagnose import RELAX, diagnose
from src.evaluate import MANY, TROUBLES, region
from src.solver import (
    Data,
    Load,
    audit,
    by_hand,
    check,
    flow,
    loops_of,
    pieces,
    read_data,
    solve,
    times,
    within,
)

LONG = 1e6


def make(km, loads, trucks=MANY, drive=540, duty=780):
    """距離の表と、(発地, 着地, 便の数) の並びから、時速60km、積み降ろし90分の例を作る。"""
    places = tuple((chr(65 + i), 0, 0) for i in range(len(km)))
    kinds = tuple(Load(f"荷主{k}", *v) for k, v in enumerate(loads))
    return Data(places, tuple(map(tuple, km)), kinds, trucks, 60, 90, drive, duty)


def triangle(side, trucks=MANY):
    """問題設定の小例。3地点が互いに side km 離れ、便が A→B→C→A と並ぶ。"""
    km = [[0 if i == j else side for j in range(3)] for i in range(3)]
    return make(km, [(0, 1, 1), (1, 2, 1), (2, 0, 1)], trucks)


def two_pairs(trucks):
    """AとBの往復、CとDの往復。二つの組は100km離れている。"""
    km = [[0, 50, 100, 100], [50, 0, 100, 100], [100, 100, 0, 50], [100, 100, 50, 0]]
    return make(km, [(0, 1, 1), (1, 0, 1), (2, 3, 1), (3, 2, 1)], trucks, 540, 900)


def tiny(rng, drive=540, duty=780):
    """4地点、便が4〜6本の乱数の例。距離は対称とは限らない。"""
    km = [[0 if i == j else rng.randint(40, 220) for j in range(4)] for i in range(4)]
    pairs = rng.sample([(i, j) for i in range(4) for j in range(4) if i != j], 4)
    counts = [1] * 4
    for _ in range(rng.randint(0, 2)):
        counts[rng.randrange(4)] += 1
    return make(km, [(a, b, n) for (a, b), n in zip(pairs, counts, strict=True)], 9, drive, duty)


def every(data):
    """便を1本ずつ車に割り当てる方法と、車ごとの順番をすべて試す。

    Returns
    -------
    dict
        使う台数から、空で走る距離の最小値への対応。
    """
    jobs = [v for v in data.loads for _ in range(v.count)]
    memo = {}

    def one(group):
        """1台が group の便を運ぶときの、最小の空走行。1日で回れなければ None。"""
        if group not in memo:
            found = []
            for order in permutations(group):
                gaps = [
                    data.km[jobs[a].b][jobs[b].a]
                    for a, b in zip(order, order[1:] + order[:1], strict=True)
                ]
                km = sum(gaps) + sum(data.km[jobs[k].a][jobs[k].b] for k in group)
                if within(data, km, len(group)):
                    found.append(sum(gaps))
            memo[group] = min(found, default=None)
        return memo[group]

    best = {}
    for owner in product(range(len(jobs)), repeat=len(jobs)):
        # 車の番号は、初めて出る順に0から付いているものだけを数える。
        if any(k > max(owner[:i], default=-1) + 1 for i, k in enumerate(owner)):
            continue
        groups = [tuple(i for i, k in enumerate(owner) if k == t) for t in range(max(owner) + 1)]
        empties = [one(g) for g in groups]
        if None not in empties:
            best[len(groups)] = min(best.get(len(groups), LONG), sum(empties))
    return best


def test_small_example():
    """一辺120kmなら1台で空走行0。200kmなら流れは0でも、1日で回れず600kmになる。"""
    near, far = triangle(120), triangle(200)
    assert flow(near)[0] == flow(far)[0] == 0
    found = solve(near)
    assert (found.empty, found.trucks) == (0, 1)
    assert times(near, 360, 3) == (360, 660)
    found = solve(far)
    assert (found.empty, found.trucks) == (600, 3)


def test_flow_can_split_into_two_pieces():
    """流れの答えが0でも、輪が二つに分かれれば、1台では空走行が要る。"""
    assert flow(two_pairs(2)) == (0, {})
    assert pieces(two_pairs(2), {}) == [[0, 1], [2, 3]]
    assert (solve(two_pairs(2)).empty, solve(two_pairs(2)).trucks) == (0, 2)
    assert (solve(two_pairs(1)).empty, solve(two_pairs(1)).trucks) == (200, 1)


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """乱数の小例で、台数の上限ごとに、全列挙と一致する。輪を絞り込む解き方でも同じ。"""
    data = tiny(random.Random(seed))
    best = every(data)
    for trucks in range(1, 7):
        limited = replace(data, trucks=trucks)
        answers = [v for n, v in best.items() if n <= trucks]
        for columns in (1800, 8):
            found = solve(limited, columns=columns)
            if not answers:
                assert found.status == "実行不能"
            elif found.status == "最適":
                assert found.empty == min(answers) and not audit(limited, found)[2]
            else:
                assert columns == 8 and found.bound <= min(answers) + 1e-6
    if best:
        assert solve(data, "trucks").trucks == min(best)


@pytest.mark.parametrize("seed", range(20))
def test_equals_flow_without_daily_limits(seed):
    """1日の上限と台数の上限がなければ、最小費用流の答えと一致する。"""
    data = tiny(random.Random(100 + seed), LONG, LONG)
    # 最小費用流は、三角不等式を満たさない表では、途中の地点を通ることがある。
    cost = flow(data)[0]
    assert solve(data).empty >= cost
    near = [list(row) for row in data.km]
    for m, i, j in product(range(4), repeat=3):
        near[i][j] = min(near[i][j], near[i][m] + near[m][j])
    data = replace(data, km=tuple(map(tuple, near)))
    assert solve(data).empty == flow(data)[0] == cost


@pytest.mark.parametrize("seed", range(6))
def test_reduced_columns_give_the_same_answer(seed):
    """輪が数百本ある例で、絞り込んでも、全部渡したときと答えが同じ。"""
    data = region(random.Random(seed), 12, 660)
    full = solve(data)
    small = solve(data, columns=max(full.pool // 3, 60))
    assert full.status == "最適"
    if small.status == "最適":
        assert small.empty == full.empty
    else:
        assert small.bound <= full.empty + 1e-6 <= small.empty + 2e-6


@pytest.mark.parametrize("seed", range(20))
def test_outside_loads_match_enumeration(seed):
    """外に頼む便の最小の数が、残す便を全部試した結果と一致する。"""
    data = replace(tiny(random.Random(200 + seed)), trucks=2)
    answers = []
    for kept in product(*(range(v.count + 1) for v in data.loads)):
        loads = tuple(replace(v, count=n) for v, n in zip(data.loads, kept, strict=True))
        best = every(replace(data, loads=loads)) if sum(kept) else {0: 0}
        left = sum(v.count for v in data.loads) - sum(kept)
        answers += [(left, v) for n, v in best.items() if n <= 2]
    found = solve(data, "outside")
    assert (sum(found.outside.values()), found.empty) == min(answers)


def test_exact_limits_are_allowed():
    """運転と拘束の上限ちょうどは認め、1分でも超えると認めない。"""
    data = triangle(120)
    assert solve(replace(data, trucks=1, drive_limit=360, duty_limit=660)).status == "最適"
    assert solve(replace(data, trucks=1, drive_limit=359)).status == "実行不能"
    assert solve(replace(data, trucks=1, duty_limit=659)).status == "実行不能"


@pytest.mark.parametrize("name", TROUBLES)
def test_diagnosis(name):
    """運びきれない条件では原因を返し、対応の量をかければ計画が立つ。"""
    data = TROUBLES[name](read_data())
    if solve(data).status == "最適":
        return
    report = diagnose(data)
    assert report.causes and set(report.needs) == set(RELAX)
    more = report.needs["車を増やす"]
    if more:
        assert solve(replace(data, trucks=data.trucks + more)).status == "最適"
        assert solve(replace(data, trucks=data.trucks + more - 1)).status == "実行不能"
    assert not audit(data, solve(data, "outside"))[2]


def test_base_case():
    """基本条件の解が要望を守り、流れの下界以上、今のやり方以下になる。"""
    data = read_data()
    found = solve(data)
    empty, trucks, problems = audit(data, found)
    assert not problems and (empty, trucks) == (found.empty, found.trucks)
    assert flow(data)[0] <= empty <= by_hand(data)[0]
    assert len(loops_of(data)) == found.pool


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, places=(d.places[0], *d.places[:-1])),
        lambda d: replace(d, km=d.km[:-1]),
        lambda d: replace(d, km=tuple(tuple(0 for _ in row) for row in d.km)),
        lambda d: replace(d, loads=(replace(d.loads[0], a=99),)),
        lambda d: replace(d, loads=(replace(d.loads[0], b=d.loads[0].a),)),
        lambda d: replace(d, loads=(replace(d.loads[0], count=-1),)),
        lambda d: replace(d, trucks=-1),
        lambda d: replace(d, speed=0),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
