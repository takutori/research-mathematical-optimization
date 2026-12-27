"""枠への割り当てを、小例の全列挙と独立な検算で確かめる。"""

import itertools
import random
import shutil
from dataclasses import replace

import networkx as nx
import pytest

from src.build_data import sample
from src.diagnose import bounds, causes, diagnose
from src.report import rows
from src.rule import current_rule
from src.solver import KINDS, RELAX, ROOT, Data, audit, conflicts, read_data, solve


def ring(slots=3, machines=3):
    """5件の注文が、隣どうしで治具を共有して輪になる小例を作る。"""
    jigs = {f"J{n}": 1 for n in range(1, 6)}
    orders = {
        "A": (("J5", "J1"), None, "ふつう"),
        "B": (("J1", "J2"), None, "ふつう"),
        "C": (("J2", "J3"), None, "ふつう"),
        "D": (("J3", "J4"), None, "ふつう"),
        "E": (("J4", "J5"), None, "ふつう"),
    }
    return Data(orders, jigs, machines, slots)


def random_case(seed):
    """全列挙できる大きさの入力を乱数で作る。"""
    rng = random.Random(seed)
    slots = rng.randint(2, 3)
    orders = {
        f"M{n}": (
            tuple(rng.sample(["J1", "J2", "J3"], rng.randint(0, 2))),
            rng.choice((None, None, 1, 2, 3)),
            rng.choice(KINDS),
        )
        for n in range(rng.randint(3, 6))
    }
    jigs = {"J1": 1, "J2": rng.randint(0, 2), "J3": 1}
    return Data(orders, jigs, rng.randint(1, 3), slots)


def enumerate_plans(data, horizon):
    """枠への入れ方をすべて試し、空いた枠を後ろに残さないものを返す。"""
    for chosen in itertools.product(range(1, horizon + 1), repeat=len(data.orders)):
        if max(chosen) == len(set(chosen)):
            yield dict(zip(data.orders, chosen, strict=True))


def best(data):
    """要望を守る計画の、最小の枠の数を全列挙で求める。"""
    values = [
        audit(data, plan)["used"]
        for plan in enumerate_plans(data, data.slots)
        if not audit(data, plan)["problems"]
    ]
    return min(values, default=None)


def test_ring():
    """輪の小例は、どの2件の組でも2枠で足りるように見えて、3枠要る。"""
    found = solve(ring())
    assert (found.status, found.used) == ("最適", 3)
    assert solve(ring(slots=2)).status == "実行不能"
    assert max(map(len, nx.find_cliques(nx.Graph(conflicts(ring()))))) == 2
    assert solve(ring(), linear=True).used == pytest.approx(2)


@pytest.mark.parametrize("seed", range(80))
def test_enumeration(seed):
    """全列挙の最小の枠の数、または実行不能と一致し、式の書き方で変わらない。"""
    data = random_case(seed)
    expected = best(data)
    for pairwise, ordered in itertools.product((False, True), repeat=2):
        found = solve(data, pairwise=pairwise, ordered=ordered)
        assert found.used == expected
        assert found.status == ("実行不能" if expected is None else "最適")
        if found.plan:
            assert not audit(data, found.plan)["problems"]


@pytest.mark.parametrize("seed", range(80))
def test_least_relaxation(seed):
    """緩める量の最小値が、上限を1ずつ緩めた全列挙と一致する。"""
    data = random_case(seed)
    if best(data) is not None:
        return

    def first(cases):
        return next((n for n, case in enumerate(cases) if best(case) is not None), None)

    def compare(name, amount):
        need = solve(data, name)
        assert need.status == ("実行不能" if amount is None else "最適")
        if amount is not None:
            assert sum(need.extra.values()) == amount

    top = len(data.orders)
    # 納期のない注文だけが、増やした枠を使える。
    fixed = {
        i: (jigs, None if due is None else min(due, data.slots), kind)
        for i, (jigs, due, kind) in data.orders.items()
    }
    longer = [replace(data, orders=fixed, slots=data.slots + n) for n in range(4)]
    if (amount := first(longer)) is not None or solve(data, RELAX[0]).status == "実行不能":
        compare(RELAX[0], amount)
    compare(RELAX[1], first(replace(data, machines=data.machines + n) for n in range(top + 1)))
    grown = [
        (sum(add), replace(data, jigs={j: c + a for (j, c), a in zip(data.jigs.items(), add)}))
        for add in itertools.product(range(3), repeat=3)
    ]
    enough = [n for n, case in sorted(grown, key=lambda g: g[0]) if best(case) is not None]
    if enough and enough[0] <= 2:
        compare(RELAX[2], enough[0])
    late = [
        sum(max(0, t - data.due(i)) for i, t in plan.items())
        for plan in enumerate_plans(data, data.slots)
        if all("納期" in text for text in audit(data, plan)["problems"])
    ]
    compare(RELAX[3], min(late, default=None))
    drop = next(
        n
        for n in range(top + 1)
        for out in itertools.combinations(data.orders, n)
        if n == top
        or best(replace(data, orders={i: v for i, v in data.orders.items() if i not in out}))
        is not None
    )
    compare(RELAX[4], drop)


@pytest.mark.parametrize("seed", range(12))
def test_random_weeks(seed):
    """業務の大きさでも検算に合格し、下限以上、現行ルール以下になる。"""
    data = sample(random.Random(seed), 34)
    found = solve(data)
    ruled = audit(data, current_rule(data))
    if found.status == "実行不能":
        assert ruled["problems"]
        return
    assert found.status == "最適" and not audit(data, found.plan)["problems"]
    assert max(bounds(data).values()) <= found.used
    assert ruled["problems"] or found.used <= ruled["used"]
    assert not causes(data)


def test_exact_limits():
    """機械と治具がちょうど足りれば解け、1つ減らすと実行不能になる。"""
    orders = {f"M{n}": (("J1",), None, "ふつう") for n in range(4)}
    data = Data(orders, {"J1": 2}, 2, 2)
    assert solve(data).used == 2
    assert solve(replace(data, machines=1)).status == "実行不能"
    assert solve(replace(data, jigs={"J1": 1})).status == "実行不能"
    assert solve(replace(data, slots=1)).status == "実行不能"


def test_kinds_do_not_mix():
    """荒削りと精密は別の枠になり、ふつうはどちらとも一緒にできる。"""
    data = Data({"R": ((), None, "荒削り"), "F": ((), None, "精密"), "N": ((), None, "ふつう")}, {}, 9, 3)
    found = solve(data)
    assert found.used == 2 and found.plan["R"] != found.plan["F"]


def test_message():
    """治具の故障と機械の不足を、原因として文にする。"""
    data = read_data()
    text = diagnose(replace(data, jigs=data.jigs | {"J01": 0})).message()
    assert "治具は0個。何枠あっても足りません" in text and "治具を増やす" in text
    text = diagnose(replace(data, machines=3)).message()
    assert "機械は3台。12枠要ります" in text and "残業1" in text


def test_audit_finds_problems():
    """入れ忘れ、遅れ、治具・機械の超過、荒削りと精密の混在を見つける。"""
    orders = {
        "A": (("J1",), 1, "荒削り"),
        "B": (("J1",), None, "精密"),
        "C": ((), 1, "ふつう"),
        "D": ((), None, "ふつう"),
    }
    data = Data(orders, {"J1": 1}, 1, 2)
    text = " ".join(audit(data, {"A": 1, "B": 1, "C": 2})["problems"])
    for part in ("D: 入っていない", "C: 納期に遅れる", "J1が足りない", "機械が足りない", "混ざって"):
        assert part in text
    assert "使えない枠" in " ".join(audit(data, {"A": 3})["problems"])


def test_rows_match_plan():
    """明細は、どの注文も1回ずつで、並び順は機械の台数以内になる。"""
    data = read_data()
    table = rows(data, {"提案": solve(data).plan})
    assert sorted(table["order"]) == sorted(data.orders)
    assert table["line"].max() <= data.machines
    assert not table.duplicated(["slot", "line"]).any()


@pytest.mark.parametrize(
    "change",
    [
        {"orders": {}},
        {"orders": {"A": (("J9",), None, "ふつう")}},
        {"orders": {"A": (("J1", "J1"), None, "ふつう")}},
        {"orders": {"A": ((), 0, "ふつう")}},
        {"orders": {"A": ((), None, "研磨")}},
        {"jigs": {f"J{n}": -1 for n in range(1, 6)}},
        {"machines": 0},
        {"slots": 0},
    ],
)
def test_bad_input(change):
    """不備のある入力を拒む。"""
    with pytest.raises(ValueError):
        solve(replace(ring(), **change))


@pytest.mark.parametrize("change", ["種類の欠損", "小数の納期", "重複"])
def test_bad_file(tmp_path, change):
    """欠損、整数でない値、重複のあるファイルを拒む。"""
    for name in ("orders.csv", "jigs.csv", "settings.json"):
        shutil.copy(ROOT / name, tmp_path)
    path = tmp_path / "orders.csv"
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    lines[1] = {"種類の欠損": "M01,J01,,", "小数の納期": "M01,J01,1.5,ふつう", "重複": lines[2]}[change]
    path.write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_repeatable():
    """続けて解いても、前の結果が混ざらない。"""
    data = read_data()
    before = solve(data).used
    solve(ring())
    assert solve(data).used == before


def test_rough_only_week():
    """精密の注文がない週に機械を増やしても、開けていない枠には入れない。"""
    data = Data({f"M{n}": ((), 1, "荒削り") for n in range(3)}, {}, 2, 2)
    found = solve(data, "機械を増やす")
    assert found.extra == {"機械": 1}
    assert found.used == len(set(found.plan.values())) == 1
