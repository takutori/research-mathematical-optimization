"""切り出しの求解を、全列挙・手計算・境界値と照合する。"""

import math
import random
from dataclasses import replace
from itertools import pairwise

import pytest

from src.diagnose import diagnose
from src.evaluate import TROUBLES, count_patterns, random_orders
from src.report import plan_rows
from src.solver import (
    Data,
    Order,
    audit,
    check,
    every_pattern,
    first_fit,
    fits,
    read_data,
    solve,
    solve_all_patterns,
    trim,
    used,
)


def small():
    """問題設定の小例。4mを20本、3mを40本。切りしろなし。"""
    return Data((Order("A", 4000, 20), Order("B", 3000, 40)), 10000, 0, 6, 100)


def fewest_bars(data):
    """1本ずつ切り方を決めて、最小の本数を求める（動的最適化）。モデルは使わない。"""
    patterns, need = every_pattern(data), tuple(o.count for o in data.orders)
    layer, bars = {need}, 0
    while not any(sum(left) == 0 for left in layer):
        layer = {
            tuple(max(n - t, 0) for n, t in zip(left, p, strict=True))
            for left in layer
            for p in patterns
        }
        bars += 1
    return bars


def test_small_example():
    """1本から4mを1本と3mを2本取る切り方を20回使う。今のやり方は24本。"""
    data = small()
    found = solve(data)
    assert (found.bars, found.bound, found.plan) == (20, 20, (((1, 2), 20),))
    assert len(first_fit(data)) == 24


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """小さな例で、全部の切り方を書き出した整数計画、動的最適化と照合する。"""
    rng = random.Random(seed)
    data = random_orders(rng, 4, 1500, 6000, 4, max_pieces=rng.choice((2, 3, 6)))
    exact, proved = solve_all_patterns(data)
    found = solve(data)
    assert proved and exact == fewest_bars(data)
    assert found.bound <= exact <= found.bars <= len(first_fit(data))
    assert found.bars == exact
    assert not audit(data, found.plan, found.bars)


def test_collected_patterns_may_miss_the_optimum():
    """集めた切り方だけでは、最適に1本届かない例がある。下界との差で気づける。"""
    rng = random.Random(20261229 + 148)
    most = rng.choice((3, 10, 50))
    data = random_orders(rng, rng.randint(6, 12), 1500, 6000, most)
    found = solve(data)
    assert (found.bars, found.bound, found.gap) == (9, 8, 1)
    assert solve_all_patterns(data) == (8, True)


@pytest.mark.parametrize("seed", range(10))
def test_bounds_close_in(seed):
    """反復のたびに値は下がり、どの反復の下界も最後の値を超えない。"""
    found = solve(random_orders(random.Random(seed), 10, 1500, 6000, 50))
    values = [value for value, *_ in found.history]
    assert all(a >= b - 1e-6 for a, b in pairwise(values))
    assert all(floor <= found.relaxed + 1e-6 for _, floor, *_ in found.history)
    assert found.bound == math.ceil(found.relaxed - 1e-6)


def test_kerf_is_needed_only_between_pieces():
    """n本取るときに切るのは n-1 回。ちょうど使い切る切り方を認める。"""
    data = Data((Order("A", 3330, 3),), 10000, 5, 6, 10)
    assert used(data, (3,)) == 10000 and fits(data, (3,))
    assert solve(data).bars == 1
    assert solve(replace(data, kerf=6)).bars == 2


def test_piece_limit():
    """長さが余っていても、1本から取れる本数を超えない。"""
    data = Data((Order("A", 1000, 12),), 10000, 0, 6, 10)
    assert solve(data).bars == 2
    assert solve(replace(data, max_pieces=5)).bars == 3


def test_every_pattern_is_complete():
    """書き出した切り方の数が、別に数えた数と一致し、どれも上限を守る。"""
    data = read_data()
    patterns = every_pattern(data)
    assert len(patterns) == len(set(patterns)) == count_patterns(data) == 1110
    assert all(fits(data, p) for p in patterns)
    assert every_pattern(data, limit=100) is None


def test_trim_removes_only_the_extra():
    """余分に取れた分だけを除く。"""
    data = Data((Order("A", 4000, 3),), 10000, 0, 6, 10)
    assert trim(data, [((2,), 2)]) == (((2,), 1), ((1,), 1))


@pytest.mark.parametrize("seed", range(10))
def test_deferred_pieces_are_minimal(seed):
    """在庫が1本足りないとき、先に送る本数が、全部の切り方で求めた最小値以上で、下界以上になる。"""
    data = random_orders(random.Random(seed), 4, 1500, 6000, 4)
    short = replace(data, available=solve(data).bars - 1)
    found = solve(short, defer=True)
    assert found.bound <= found.value and found.value >= 1
    assert found.bars <= short.available
    assert not audit(short, found.plan, found.bars, found.value)


def test_exact_stock_is_enough():
    """在庫がちょうどなら足り、1本少ないと足りない。"""
    data = read_data()
    assert diagnose(TROUBLES["在庫が76本（ちょうど）"](data)).status == "足りる"
    report = diagnose(TROUBLES["在庫が75本"](data))
    assert (report.status, report.buy, report.defer) == ("足りない", (1, 1), (2, 2))
    assert "1本" in report.message()


def test_too_long_order_is_explained():
    """定尺より長い注文は、要る定尺の長さを返す。"""
    report = diagnose(TROUBLES["定尺が3.5mしかない"](read_data()))
    assert report.longest == 3850 and "3850mm以上" in report.message()


def test_base_case():
    """基本条件は76本で最適。明細の本数が注文と一致する。"""
    data = read_data()
    found = solve(data)
    assert (found.bars, found.bound, len(first_fit(data))) == (76, 76, 81)
    rows = plan_rows(data, found.plan)
    for order in data.orders:
        assert (rows["times"] * rows[order.name]).sum() == order.count


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, orders=()),
        lambda d: replace(d, orders=(d.orders[0], replace(d.orders[1], name=d.orders[0].name))),
        lambda d: replace(d, orders=(d.orders[0], replace(d.orders[0], name="別"))),
        lambda d: replace(d, orders=(replace(d.orders[0], count=0),)),
        lambda d: replace(d, stock=3000),
        lambda d: replace(d, kerf=-1),
        lambda d: replace(d, max_pieces=0),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
