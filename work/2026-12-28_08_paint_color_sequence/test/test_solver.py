"""色の順番の求解を、全列挙・動的最適化・境界値と照合する。"""

import random
from dataclasses import replace
from functools import cache
from itertools import combinations, permutations

import pytest

from src.diagnose import diagnose
from src.evaluate import TROUBLES, build, random_color
from src.solver import (
    RELAX,
    ROOT,
    Color,
    Data,
    audit,
    bound,
    by_rule,
    check,
    loops,
    read_data,
    solve,
)


def table(rng, size, share):
    """塗れない組を share の割合で混ぜた、乱数の洗浄時間の表。"""
    return tuple(
        tuple(
            0 if i == j else None if j and rng.random() < share else rng.randint(1, 30)
            for j in range(size)
        )
        for i in range(size)
    )


def sample(seed, count, share=0.3):
    """乱数の入力。"""
    rng = random.Random(seed)
    colors = tuple(random_color(rng, f"色{k}") for k in range(count))
    return Data(random_color(rng, "前"), colors, table(rng, count + 1, share), 40)


def shortest(wash):
    """部分集合を状態にした動的最適化で、最短の合計を求める。塗れないなら None。"""
    everyone = frozenset(range(1, len(wash)))

    @cache
    def best(j, visited):
        """visited を塗り終え、最後が j のときの最小。"""
        rest = visited - {j}
        if not rest:
            return wash[0][j] if wash[0][j] is not None else float("inf")
        return min(
            best(i, rest) + (wash[i][j] if wash[i][j] is not None else float("inf")) for i in rest
        )

    value = min(best(j, everyone) + wash[j][0] for j in everyone)
    return None if value == float("inf") else value


@pytest.mark.parametrize("seed", range(40))
def test_matches_dynamic_programming(seed):
    """9色までの乱数の例で、動的最適化と一致する。二つの定式化も同じ。"""
    data = sample(seed, 5 + seed % 5, 0.45)
    best = shortest(data.wash)
    for potential in (False, True):
        found = solve(data, potential=potential)
        if best is None:
            assert found.status == "実行不能"
        else:
            assert (found.status, found.value) == ("最適", best)
            assert audit(data, found.order)[0] == best and not audit(data, found.order)[2]


@pytest.mark.parametrize("seed", range(20))
def test_relaxed_amounts_match_enumeration(seed):
    """特別洗浄の回数と、翌日に回す色の数の最小値が、全列挙と一致する。"""
    data = sample(seed, 5, 0.75)
    special, left = [], []
    for order in permutations(range(1, 6)):
        spent, steps, _ = audit(data, order, special=True)
        special.append((sum(data.wash[i][j] is None for i, j, _ in steps), spent))
    for size in range(1, 6):
        for chosen in combinations(range(1, 6), size):
            for order in permutations(chosen):
                spent, _, problems = audit(data, order)
                if not [p for p in problems if "次に" in p]:
                    left.append((5 - size, spent))
    for name, amounts in zip(RELAX, (special, left), strict=True):
        found = solve(data, relax=name)
        if amounts:
            assert (found.amount, found.value) == min(amounts)
        else:
            assert found.status == "実行不能"


def test_bounds_are_ordered():
    """整数の条件を外した値は、割当、ポテンシャル、部分巡回路除去の順に、最適値へ近づく。"""
    data = build()
    loose, middle, tight = (bound(data, k) for k in ("割当", "ポテンシャル", "部分巡回路除去"))
    assert loose <= middle + 1e-6 and middle <= tight + 1e-6
    assert tight <= solve(data).value + 1e-6


def test_small_example():
    """問題設定の小例。白から始めず、赤、白、黄、紺の順で34分。"""
    colors = tuple(Color(n, "赤", 50, False, 10) for n in ("白", "黄", "赤", "紺"))
    # 行は、前日の黒、白、黄、赤、紺。列は、終業時、白、黄、赤、紺。
    wash = (
        (0, 30, 20, 8, 5),
        (0, 0, 5, 6, 7),
        (0, 12, 0, 5, 6),
        (0, 15, 14, 0, 5),
        (0, 30, 20, 12, 0),
    )
    data = Data(colors[0], colors, wash, 60)
    found = solve(data)
    assert (
        found.value == shortest(wash) == min(audit(data, o)[0] for o in permutations((1, 2, 3, 4)))
    )
    assert ([data.name(i) for i in found.order], found.value) == (["赤", "白", "黄", "紺"], 34)


def test_direction_matters():
    """最適な順を逆にたどると、塗れない組が出るか、洗浄が長くなる。"""
    data = build()
    found = solve(data)
    value, _, problems = audit(data, found.order[::-1])
    assert problems or value > found.value


def test_loops():
    """輪が分かれた答えを、輪ごとに分ける。"""
    assert loops({0: 1, 1: 0, 2: 3, 3: 4, 4: 2}) == [[0, 1], [2, 3, 4]]


def test_base_case():
    """基本条件の解が検算に合い、今のやり方以下になる。ファイルと作り方も一致する。"""
    data = read_data()
    assert data == build()
    found = solve(data)
    assert audit(data, found.order)[0] == found.value and not audit(data, found.order)[2]
    assert found.value <= audit(data, by_rule(data))[0]
    assert (ROOT / "wash.csv").exists()


@pytest.mark.parametrize("name", TROUBLES)
def test_troubles_are_explained(name):
    """並べられない条件では、原因と対応を返す。"""
    data = TROUBLES[name]()
    assert solve(data).status == "実行不能"
    report = diagnose(data)
    assert report.causes and all(v.status == "最適" for v in report.needs.values())


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, colors=()),
        lambda d: replace(d, colors=(d.colors[0], *d.colors[:-1])),
        lambda d: replace(d, wash=d.wash[:-1]),
        lambda d: replace(d, wash=((0, -1, *d.wash[0][2:]), *d.wash[1:])),
        lambda d: replace(d, special=-1),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
