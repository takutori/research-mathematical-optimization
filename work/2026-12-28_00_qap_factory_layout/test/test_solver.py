"""配置の計画を、全列挙と、モデルを使わない検算で確かめる。"""

import random
import shutil
from dataclasses import replace
from itertools import permutations

import pytest

from src.build_data import change, grid
from src.diagnose import diagnose
from src.rule import current_rule
from src.solver import (
    RELAX,
    ROOT,
    Data,
    Machine,
    Zone,
    audit,
    check,
    cuts,
    propose,
    read_data,
    solve,
)
from src.tabu import search


def small(moves=3):
    """手で追える小例。3台を、横一列の3区画に置く。"""
    zones = {k: Zone(10 * n, 0, True) for n, k in enumerate("左中右")}
    machines = {"P": Machine("左"), "Q": Machine("中"), "R": Machine("右")}
    products = {"甲": (5, ("P", "R")), "乙": (2, ("P", "Q")), "丙": (1, ("Q", "R"))}
    return Data(machines, zones, products, (), moves)


def tiny(seed):
    """全列挙できる大きさの条件を乱数で作る。5台を6区画に置く。"""
    rng = random.Random(seed)
    zones = {
        f"{r}{c}": Zone(12 * c, 10 * r, rng.random() < 0.6, rng.random() < 0.93)
        for r in range(2)
        for c in range(3)
    }
    names = "PQRST"
    machines = {
        i: Machine(k, rng.random() < 0.15, rng.random() < 0.3)
        for i, k in zip(names, rng.sample(list(zones), 5), strict=True)
    }
    products = {
        str(n): (rng.randint(1, 9), tuple(rng.sample(names, rng.randint(2, 4)))) for n in range(4)
    }
    apart = tuple(tuple(rng.sample(names, 2)) for _ in range(rng.randint(0, 2)))
    return Data(machines, zones, products, apart, rng.randint(1, 5))


def best(data):
    """すべての置き方を試し、要望を守る最小の運搬量を返す。なければ None。"""
    values = []
    for places in permutations(data.zones, len(data.machines)):
        found = audit(data, dict(zip(data.machines, places, strict=True)))
        if not found["problems"]:
            values.append(found["value"])
    return min(values, default=None)


def test_small_case_by_hand():
    """小例の今の配置は130、最適は90（Pを中に置く）。"""
    data = small()
    assert audit(data, data.current())["value"] == 5 * 20 + 2 * 10 + 1 * 10
    found = solve(data)
    assert found.status == "最適"
    assert found.value == pytest.approx(5 * 10 + 2 * 10 + 1 * 20) == best(data)


@pytest.mark.parametrize("seed", range(40))
def test_matches_enumeration(seed):
    """二つの式とタブーサーチを、全列挙と照合する。"""
    data = tiny(seed)
    answer = best(data)
    for form in ("cuts", "pairs"):
        found = solve(data, form=form)
        assert found.status == ("実行不能" if answer is None else "最適")
        if answer is not None:
            assert found.value == pytest.approx(answer)
            assert not audit(data, found.plan)["problems"]
            assert audit(data, found.plan)["value"] == pytest.approx(answer)
    heuristic = search(data, rounds=2000)
    if answer is None:
        assert heuristic.value is None
    else:
        assert heuristic.value == pytest.approx(answer)
        assert not audit(data, heuristic.plan)["problems"]


def test_cuts_add_up_to_distance():
    """2区画の間の仕切り線の幅を足すと、距離になる。"""
    data = read_data()
    for k in data.zones:
        for m in data.zones:
            crossed = sum(wide for wide, before in cuts(data) if (k in before) != (m in before))
            assert crossed == data.distance(k, m)


def test_base_case():
    """基本条件の最適値が、式と検算とタブーサーチで一致する。"""
    data = read_data()
    found = propose(data)
    checked = audit(data, found.plan)
    assert found.status == "最適"
    assert not checked["problems"]
    assert checked["value"] == pytest.approx(found.value)
    assert search(data).value == pytest.approx(found.value)
    assert not audit(data, data.current())["problems"]


def test_tabu_value_matches_audit_and_is_repeatable():
    """差分で更新した運搬量が検算と合い、同じ種なら同じ結果になる。"""
    data = read_data()
    one, two = search(data, rounds=3000, seed=4), search(data, rounds=3000, seed=4)
    assert one.plan == two.plan
    assert audit(data, one.plan)["value"] == pytest.approx(one.value)
    assert one.trail[0] == audit(data, data.current())["value"]
    assert min(v for v, bad in zip(one.trail, one.broken, strict=True) if not bad) == one.value


def test_no_move_keeps_layout():
    """1台も動かせなければ、今の配置がそのまま答えになる。"""
    data = replace(read_data(), max_moves=0)
    assert solve(data).plan == data.current()


def test_rule_never_gets_worse():
    """現行ルールは、要望を守り、今より悪くせず、最適値を下回らない。"""
    data = read_data()
    ruled = audit(data, current_rule(data))
    assert not ruled["problems"]
    assert solve(data).value <= ruled["value"] <= audit(data, data.current())["value"]


def with_need(data, name, amount):
    """診断が示した場所だけを緩める。"""
    zones, machines, apart = dict(data.zones), dict(data.machines), list(data.apart)
    if name == RELAX[0]:
        return replace(data, max_moves=data.max_moves + amount[0])
    for place, _ in amount[1]:
        if name == RELAX[1]:
            zones[place] = replace(zones[place], strong=True)
        elif name == RELAX[2]:
            apart = [p for p in apart if "と".join(p) != place]
        else:
            machines[place] = replace(machines[place], fixed=False)
    return replace(data, zones=zones, machines=machines, apart=tuple(apart))


@pytest.mark.parametrize("seed", range(40))
def test_diagnosis_is_enough_and_minimal(seed):
    """示した量で配置が作れ、動かす台数は1台少ないと作れない。"""
    data = tiny(seed)
    if best(data) is not None:
        return
    report = diagnose(data)
    assert report.causes and "ありません" in report.message()
    for name, need in report.needs.items():
        if need:
            assert best(with_need(data, name, need)) is not None
    if need := report.needs[RELAX[0]]:
        assert best(replace(data, max_moves=data.max_moves + need[0] - 1)) is None
    else:
        assert best(replace(data, max_moves=5)) is None


def test_floor_diagnosis():
    """床の強い区画が2つに減ると、1区画の補強を示す。"""
    data = read_data()
    zones = {
        k: replace(z, strong=z.strong and k in ("B3", "A3")) for k, z in data.zones.items()
    }
    report = diagnose(replace(data, zones=zones))
    assert "床" in report.causes
    assert report.needs["床を補強する"][0] == 1
    assert report.needs["動かす台数を増やす"] is None


@pytest.mark.parametrize("seed", range(5))
def test_changed_conditions_agree(seed):
    """条件を変えても、最適値と検算が合い、タブーサーチは下回らない。"""
    data = change(read_data(), random.Random(seed))
    check(data)
    found, heuristic = solve(data), search(data, rounds=5000)
    if found.status == "実行不能":
        assert heuristic.value is None
    else:
        assert audit(data, found.plan)["value"] == pytest.approx(found.value)
        assert not audit(data, found.plan)["problems"]
        assert heuristic.value >= found.value - 1e-6


def test_propose_keeps_the_better_layout_when_time_is_short():
    """時間切れでも、タブーサーチの配置より悪い答えは返さない。"""
    data = grid(random.Random(1), 4, 4, True)
    found = propose(data, time_limit_s=0.01)
    assert found.status == "打切り"
    assert found.value <= search(data, 5000).value
    assert audit(data, found.plan)["value"] == pytest.approx(found.value)


def test_grid_is_valid():
    """難しさの比較に使う条件が、入力の検査を通る。"""
    for dense in (True, False):
        check(grid(random.Random(0), 4, 3, dense))


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("machines.csv", "旋盤,C5", "旋盤,Z9"),
        ("machines.csv", "旋盤,C5", "旋盤,C6"),
        ("machines.csv", "旋盤,C5,0", "旋盤,C5,x"),
        ("machines.csv", "旋盤,C5", "切断機,C5"),
        ("products.csv", "カバー,12", "カバー,-1"),
        ("products.csv", "カバー,12", "カバー,nan"),
        ("products.csv", "マシニング", "未登録"),
        ("zones.csv", "A2,18", "A2,6"),
        ("settings.json", '"max_moves": 5', '"max_moves": 5.5'),
        ("settings.json", '["プレス機", "検査室"]', '["プレス機", "プレス機"]'),
    ],
)
def test_bad_input(tmp_path, name, old, new):
    """入力の不備を、求解の前に知らせる。"""
    for file in ("machines.csv", "zones.csv", "products.csv", "settings.json"):
        shutil.copy(ROOT / file, tmp_path)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert old in text
    (tmp_path / name).write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)
