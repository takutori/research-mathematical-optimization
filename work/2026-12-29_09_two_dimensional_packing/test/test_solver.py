"""荷台への配置の求解を、全列挙・手計算・境界値と照合する。"""

import random
from dataclasses import replace
from itertools import product

import pytest

from src.diagnose import diagnose
from src.evaluate import TROUBLES
from src.solver import (
    DEPTH,
    HEIGHT,
    Box,
    Data,
    Place,
    apart,
    area_bound,
    audit,
    by_hand,
    check,
    length_of,
    read_data,
    read_stack,
    shapes,
    solve,
    support,
)


def small(depth=300):
    """問題設定の小例。130cm四方の木箱2つと、100×60cmの台。隙間なし。"""
    boxes = (Box("木箱1", (130, 130)), Box("木箱2", (130, 130)), Box("台", (100, 60)))
    return Data(boxes, (237, depth), 0)


def can_place(data, depth, i=0, placed=()):
    """奥行き depth の中に全部を置けるかを、整数の座標をすべて試して調べる。"""
    if i == len(data.boxes):
        return True
    limits = [depth if k == DEPTH else data.bed[k] for k in range(len(data.bed))]
    for turned, size in shapes(data, i):
        ranges = [range(n - s + 1) for n, s in zip(limits, size, strict=True)]
        for at in product(*ranges):
            spot = Place(i, at, size, turned)
            if all(apart(data, spot, p) for p in placed) and can_place(
                data, depth, i + 1, (*placed, spot)
            ):
                return True
    return False


def shortest(data):
    """全列挙で、使う奥行きの最小値を求める。"""
    return next(depth for depth in range(1, 100) if can_place(data, depth))


def tiny(rng, axes, count, gap=0):
    """数cmの荷物だけの、全列挙できる例。"""
    bed = (rng.randint(4, 6), 50, *([rng.randint(3, 4)] * (axes - 2)))
    boxes = tuple(
        Box(str(k), tuple(rng.randint(1, 3) for _ in range(axes)), rng.random() < 0.7)
        for k in range(count)
    )
    return Data(boxes, bed, gap)


def test_small_example():
    """木箱は横に並ばないので、面積の合計では足りる奥行きでも載らない。"""
    data = small()
    assert area_bound(data) == 168
    found = solve(data)
    assert (found.status, found.length) == ("最適", 260)
    assert solve(small(259), leave=True).left != ()
    assert solve(small(260), leave=True).left == ()


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """2次元の荷物4個の例で、全列挙と一致する。強い式や Big M の大きさによらない。"""
    rng = random.Random(seed)
    data = tiny(rng, 2, 4, gap=seed % 2)
    best = shortest(data)
    for options in ({}, {"strong": False}, {"strong": False, "big_m": 10}):
        found = solve(data, **options)
        assert (found.status, found.length) == ("最適", best)
        assert not audit(data, found.places)


@pytest.mark.parametrize("seed", range(20))
def test_three_dimensions_match_enumeration(seed):
    """3次元の箱4個の例で、全列挙と一致する。"""
    data = tiny(random.Random(seed), 3, 4)
    found = solve(data, settle=True)
    assert (found.status, found.length) == ("最適", shortest(data))
    assert not audit(data, found.places)


@pytest.mark.parametrize("seed", range(20))
def test_left_boxes_are_minimal(seed):
    """荷台に入りきらないとき、残す荷物の数が全列挙と一致する。"""
    rng = random.Random(seed)
    data = tiny(rng, 2, 4)
    data = replace(data, bed=(data.bed[0], rng.randint(2, 4)))
    most = max(
        mask.bit_count()
        for mask in range(16)
        if can_place(
            replace(data, boxes=tuple(b for k, b in enumerate(data.boxes) if mask >> k & 1)),
            data.bed[DEPTH],
        )
    )
    found = solve(data, leave=True)
    assert found.status == "最適" and len(found.left) == 4 - most
    assert not audit(data, found.places, found.left, data.bed[DEPTH])


def test_identical_boxes():
    """同じ大きさの荷物ばかりでも、対称性の式が正しい答えを消さない。"""
    data = Data(tuple(Box(str(k), (3, 2)) for k in range(5)), (6, 50), 0)
    assert solve(data).length == shortest(data) == 5


def test_gap_is_needed_only_between_boxes():
    """隙間は荷物の間にだけ要る。壁との間には要らない。"""
    data = Data((Box("a", (50, 60)), Box("b", (50, 60))), (105, 200), 5)
    assert solve(data).length == 60
    assert solve(replace(data, bed=(104, 200))).length == 105


def test_turning_can_help():
    """回せば横に並ぶ荷物も、回せなければ前後に並べるしかない。"""
    boxes = (Box("a", (60, 100), False), Box("b", (100, 60), False))
    data = Data(boxes, (120, 300), 0)
    assert solve(data).length == 160
    free = replace(data, boxes=(boxes[0], replace(boxes[1], turn=True)))
    assert solve(free).length == 100


def test_stacking_shortens_the_depth():
    """天井が高ければ重ねて、奥行きを半分にできる。"""
    boxes = (Box("a", (100, 100, 100)), Box("b", (100, 100, 100)))
    assert solve(Data(boxes, (100, 500, 199))).length == 200
    found = solve(Data(boxes, (100, 500, 200)), settle=True)
    assert found.length == 100
    assert sorted(p.at[HEIGHT] for p in found.places) == [0, 100]
    assert set(support(found.places).values()) == {1.0}


def test_support_share():
    """半分だけ下の箱に載っている荷物の割合は0.5になる。"""
    low = Place(0, (0, 0, 0), (100, 100, 50), False)
    high = Place(1, (50, 0, 50), (100, 100, 50), False)
    assert support((low, high)) == {0: 1.0, 1: 0.5}


def test_exact_depth_is_enough():
    """ちょうどの奥行きなら載り、短ければ、足りない長さを返す。"""
    data = read_data()
    assert diagnose(TROUBLES["荷台の奥行きが600cm（ちょうど）"](data)).status == "載る"
    report = diagnose(TROUBLES["荷台の奥行きが590cm"](data))
    assert (report.status, report.longer) == ("載らない", (10, 10))
    assert "あと10cm" in report.message()


def test_too_wide_box_is_explained():
    """荷台の幅に収まらない荷物は、名前を挙げて返す。"""
    report = diagnose(TROUBLES["幅240cmの板が増える"](read_data()))
    assert report.status == "載らない" and "板" in report.causes[0]
    assert report.left == ("板",)


def test_base_case():
    """基本条件は600cmで載る。今のやり方は705cmで、荷台からはみ出す。"""
    data = read_data()
    found = solve(data)
    assert (found.status, found.length) == ("最適", 600)
    assert not audit(data, found.places, depth=data.bed[DEPTH])
    hand = by_hand(data)
    assert length_of(hand) == 705 and not audit(data, hand)
    assert audit(data, hand, depth=data.bed[DEPTH])


def test_stack_example():
    """3次元の小さな例は、重ねて240cm、床に並べるだけなら400cm。"""
    data = read_stack()
    assert solve(data).length == 240
    flat = Data(tuple(Box(b.name, b.size[:2]) for b in data.boxes), data.bed[:2])
    assert solve(flat).length == 400


@pytest.mark.parametrize(
    "change",
    [
        lambda d: replace(d, boxes=()),
        lambda d: replace(d, boxes=(d.boxes[0], d.boxes[0])),
        lambda d: replace(d, boxes=(Box("負", (0, 10)),)),
        lambda d: replace(d, boxes=(Box("高さがある", (10, 10, 10)),)),
        lambda d: replace(d, boxes=(Box("小数", (10.5, 10)),)),
        lambda d: replace(d, gap=-1),
        lambda d: replace(d, bed=(237,)),
    ],
)
def test_bad_input_is_rejected(change):
    """入力の不備は、求解の前に知らせる。"""
    with pytest.raises(ValueError):
        check(change(read_data()))
