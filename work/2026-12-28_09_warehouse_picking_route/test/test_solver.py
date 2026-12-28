"""集める順番の求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import combinations, permutations

import pytest

from src.build_data import random_picks
from src.diagnose import diagnose
from src.evaluate import TROUBLES, block, order_of
from src.solver import (
    Data,
    Pick,
    audit,
    check,
    read_data,
    s_shape,
    solve,
    unreachable,
    walk,
)


def small(heavy_first=False):
    """問題設定の小例。通路2本、棚4つ、真ん中の横の通路なし。"""
    picks = (Pick("ア", 1, 2, False), Pick("イ", 2, 3, False), Pick("ウ", 2, 1, heavy_first))
    return Data(2, 4, 4, 2, 0, picks, (), heavy_first)


def shortest(data):
    """すべての順番を試した、最短の距離。"""
    numbers, found = range(1, len(data.stops)), []
    for order in permutations(numbers):
        kinds = [data.stops[i].heavy for i in order]
        if not data.heavy_first or kinds == sorted(kinds, reverse=True):
            found.append(walk(data, order))
    return min(found)


def test_small_example():
    """倉庫を1周する26mが最短。重いウが先なら、同じ輪をウから回る。S字は38m。"""
    assert solve(small()).value == 26
    data = small(True)
    found = solve(data)
    names = [data.stops[i].items[0] for i in found.order]
    assert (found.value, names) == (26, ["ウ", "イ", "ア"])
    assert audit(data, s_shape(data))[0] == 38


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """7品までの乱数の例で、全列挙と一致する。通れない所と、重い品の決まりも含む。"""
    rng = random.Random(seed)
    data = order_of(seed, 1 + seed % 7, 0.5, block(rng, seed % 4), heavy_first=seed % 3 > 0)
    found = solve(data)
    if unreachable(data):
        assert found.status == "実行不能"
        return
    assert (found.status, found.value) == ("最適", shortest(data))
    length, _, problems = audit(data, found.order)
    assert length == found.value and not problems


def test_same_shelf_is_one_stop():
    """同じ棚の軽い品は1回で集める。重い品は別に寄る。"""
    picks = (Pick("ア", 1, 2, False), Pick("イ", 1, 2, False), Pick("ウ", 1, 2, True))
    data = Data(2, 4, 4, 2, 0, picks)
    assert len(data.stops) == 3
    assert solve(data).value == 8


@pytest.mark.parametrize("seed", range(10))
def test_open_places_are_minimal(seed):
    """空ける場所が1つ少ないと、どの組を選んでも集められない。"""
    rng = random.Random(seed)
    data = order_of(seed, 20, blocked=block(rng, 9))
    if not unreachable(data):
        return
    report = diagnose(data)
    for opened in combinations(data.blocked, len(report.opened) - 1):
        left = tuple(b for b in data.blocked if b not in opened)
        assert unreachable(replace(data, blocked=left))
    done = replace(data, blocked=tuple(b for b in data.blocked if b not in report.opened))
    assert solve(done).value == report.after.value


@pytest.mark.parametrize("name", TROUBLES)
def test_troubles_are_explained(name):
    """行けない品が出る条件では、品の名前と対応を返す。"""
    report = diagnose(TROUBLES[name]())
    assert report.items and report.opened
    assert report.items[0] in report.message()


def test_blocking_never_shortens():
    """通れない所が増えると、距離は同じか長くなる。"""
    data = read_data()
    assert solve(replace(data, blocked=())).value <= solve(data).value


def test_base_case():
    """基本条件の解が検算に合い、今のやり方以下になる。"""
    data = read_data()
    found, now = solve(data), s_shape(data)
    length, _, problems = audit(data, found.order)
    assert length == found.value and not problems
    assert not audit(data, now)[2] and length <= audit(data, now)[0]
    assert data.picks == random_picks(random.Random(7), 24)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, picks=()),
        lambda d: replace(d, picks=(d.picks[0], d.picks[0])),
        lambda d: replace(d, picks=(replace(d.picks[0], bay=11),)),
        lambda d: replace(d, blocked=((9, 1),)),
        lambda d: replace(d, middle=10),
        lambda d: replace(d, bay_m=0),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
