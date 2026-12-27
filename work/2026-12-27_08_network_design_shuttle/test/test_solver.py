"""定期便の区間と便数を、小例の全列挙と独立な検算で確かめる。"""

import itertools
import random
import shutil
from dataclasses import replace

import pytest

from src.diagnose import diagnose
from src.evaluate import scaled
from src.rule import current_rule
from src.solver import RELAX, ROOT, Data, audit, read_data, solve


def small(trips=9, arrivals=9):
    """工場から倉庫 A と B へ8枚ずつ送る小例を作る。1便に16枚積める。"""
    lanes = {("工場", "A"): 100, ("工場", "B"): 100, ("A", "B"): 30, ("B", "A"): 30}
    demand = {("工場", "A"): 8, ("工場", "B"): 8}
    return Data(lanes, demand, 16, 1, trips, {"A": arrivals, "B": arrivals})


def random_case(seed):
    """2工場・2倉庫の、全列挙できる入力を乱数で作る。"""
    rng = random.Random(seed)
    lanes = {(p, w): rng.randint(20, 90) for p in "甲乙" for w in "AB"}
    lanes |= {("A", "B"): rng.randint(5, 60), ("B", "A"): rng.randint(5, 60)}
    demand = {(p, w): rng.randint(0, 5) for p in "甲乙" for w in "AB"}
    arrivals = {w: rng.randint(1, 4) for w in "AB"}
    return Data(lanes, demand, rng.randint(2, 5), rng.randint(0, 5), rng.randint(2, 6), arrivals)


def plans(data):
    """荷物ごとに、もう一方の倉庫を経由する枚数を全列挙し、検算の結果を順に返す。"""
    keys = list(data.demand)
    for via in itertools.product(*(range(data.demand[k] + 1) for k in keys)):
        flow, load = {}, dict.fromkeys(data.lanes, 0)
        for (p, w), v in zip(keys, via, strict=True):
            other = "B" if w == "A" else "A"
            for a, amount in (((p, w), data.demand[p, w] - v), ((p, other), v), ((other, w), v)):
                if amount:
                    flow[(p, w), a] = amount
                    load[a] += amount
        yield audit(data, {a: -(-v // data.size) for a, v in load.items()}, flow)


def enumerate_best(data):
    """上限を守る計画の最小費用を、全列挙で求める。"""
    return min((c["cost_yen"] for c in plans(data) if not c["problems"]), default=None)


def test_small_case():
    """途中まで混ぜる手計算と一致する。"""
    found = solve(small())
    assert (found.status, found.cost_yen) == ("最適", 138)
    assert sum(found.trips.values()) == 2
    trips, flow = current_rule(small())
    assert audit(small(), trips, flow)["cost_yen"] == 200


def test_strong_inequality():
    """小例では、強い不等式を加えた線形緩和だけで整数の答えに届く。"""
    assert solve(small(), linear=True).cost_yen == pytest.approx(138)
    assert solve(small(), linear=True, strong=False).cost_yen == pytest.approx(100)


@pytest.mark.parametrize("seed", range(60))
def test_enumeration(seed):
    """全列挙の最小費用、または実行不能と一致し、強い不等式の有無で変わらない。"""
    data = random_case(seed)
    found, best = solve(data), enumerate_best(data)
    assert found.cost_yen == best
    assert found.status == ("実行不能" if best is None else "最適")
    assert solve(data, strong=False).cost_yen == best


@pytest.mark.parametrize("seed", range(10))
def test_audit_on_random_changes(seed):
    """条件を変えても、提案が独立の検算に合格し、現行ルールより高くならない。"""
    data = scaled(read_data(), 0.85, random.Random(seed))
    found = solve(data)
    checked = audit(data, found.trips, found.flow)
    assert not checked["problems"] and not checked["missing"]
    assert checked["cost_yen"] == found.cost_yen
    assert solve(data, linear=True).cost_yen <= found.cost_yen + 1e-6
    ruled = audit(data, *current_rule(data))
    assert not ruled["missing"]
    assert ruled["problems"] or found.cost_yen <= ruled["cost_yen"]


def test_exact_limits():
    """上限がちょうど足りれば解け、1便減らすと実行不能になる。"""
    assert solve(small(trips=2, arrivals=1)).status == "最適"
    assert solve(small(trips=1, arrivals=1)).status == "実行不能"
    assert solve(small(trips=2, arrivals=0)).status == "実行不能"


@pytest.mark.parametrize("seed", range(60))
def test_least_relaxation(seed):
    """緩める量の最小値が、全列挙と一致する。"""
    data = random_case(seed)
    if solve(data).status == "最適":
        return
    loose = replace(data, trips=99, arrivals=dict.fromkeys("AB", 99))
    trips_only, bays_only, both = [], [], []
    for checked in plans(loose):
        count = checked["arrivals"]
        bays = sum(max(0, count[w] - data.arrivals[w]) for w in "AB")
        more = max(0, sum(count.values()) - data.trips)
        both.append(bays + more)
        if not bays:
            trips_only.append(more)
        if not more:
            bays_only.append(bays)
    for name, amounts in zip(RELAX, (trips_only, bays_only, both), strict=False):
        need = solve(data, name)
        assert need.status == ("最適" if amounts else "実行不能")
        if amounts:
            assert sum(need.extra.values()) == min(amounts)
    need = solve(data, RELAX[3])
    cuts = itertools.product(*(range(b + 1) for b in data.demand.values()))
    amount = sum(need.extra.values())
    assert all(
        enumerate_best(
            replace(data, demand={k: b - c for (k, b), c in zip(data.demand.items(), cut, strict=True)})
        )
        is None
        for cut in cuts
        if sum(cut) == amount - 1
    )


def test_message():
    """便の不足、着車の上限、切れた区間を、原因として文にする。"""
    text = diagnose(scaled(read_data(), 1.2)).message()
    assert "使えるのは38便" in text and "着車の上限を超えます" in text
    text = diagnose(scaled(read_data(), 0.8, closed=("埼玉", "仙台"))).message()
    assert "使える区間では届かない荷物があります（岡山工場→仙台）" in text
    assert "出荷を見送る: 合計4" in text


@pytest.mark.parametrize(
    "change",
    [
        {"demand": {}},
        {"demand": {("工場", "A"): -1}},
        {"demand": {("工場", "C"): 1}},
        {"lanes": {("A", "工場"): 1}},
        {"lanes": {("A", "A"): 1}},
        {"lanes": {("工場", "C"): 1}},
        {"size": 0},
        {"trips": -1},
    ],
)
def test_bad_input(change):
    """不備のある入力を拒む。"""
    with pytest.raises(ValueError):
        solve(replace(small(), **change))


@pytest.mark.parametrize(
    ("old", "new"), [("仙台,21", "仙台,"), ("仙台,21", "仙台,1.5"), ("栃木工場,埼玉", "栃木工場,仙台")]
)
def test_bad_file(tmp_path, old, new):
    """欠損、整数でない値、重複のあるファイルを拒む。"""
    for name in ("lanes.csv", "demand.csv", "settings.json"):
        shutil.copy(ROOT / name, tmp_path)
    path = tmp_path / "demand.csv"
    text = path.read_text(encoding="utf-8-sig")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_repeatable():
    """続けて解いても、前の結果が混ざらない。"""
    data = read_data()
    before = solve(data).cost_yen
    solve(scaled(data, 0.8))
    assert solve(data).cost_yen == before
