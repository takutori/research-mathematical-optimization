"""日ごとの生産量を、手計算、動的計画法、モデルを使わない検算で確かめる。"""

import random
import shutil
from dataclasses import replace
from functools import cache

import pytest

from src.diagnose import diagnose
from src.solver import RELAX, ROOT, Data, Item, audit, check, read_data, solve, stagewise


def single(demand=(10, 10, 40), room=1000):
    """1品目だけの小例。段取り1回100円、1個を1日持つと2円。"""
    item = Item("組立", 1, 0, 100, 2, 0, 0, 1)
    return Data({"製品": item}, {}, {"製品": demand}, {"組立": (room,) * len(demand)})


def pair(rng, days=3):
    """製品1つと部品1つの、小さな条件を乱数で作る。"""
    items = {
        "製品": Item(
            "組立",
            1,
            rng.randint(0, 2),
            rng.randint(5, 40),
            rng.randint(2, 6),
            rng.randint(0, 3),
            rng.randint(0, 1),
            rng.randint(1, 2),
        ),
        "部品": Item(
            "加工",
            1,
            rng.randint(0, 2),
            rng.randint(5, 40),
            rng.randint(0, 2),
            rng.randint(0, 5),
            rng.randint(0, 2),
            rng.randint(1, 3),
        ),
    }
    return Data(
        items,
        {("部品", "製品"): rng.randint(1, 2)},
        {"製品": tuple(rng.randint(0, 3) for _ in range(days))},
        {k: tuple(rng.randint(2, 7) for _ in range(days)) for k in ("組立", "加工")},
    )


def dynamic(data, relax=None):
    """在庫の組を状態にして、すべての作り方を調べる。pair の形だけに使える。

    relax を指定したときは、費用の代わりに、緩める量の合計を最小にする。計画がなければ None。
    """
    a, b = data.items["製品"], data.items["部品"]
    ratio = data.bom["部品", "製品"]
    top = 12

    def cost(item, room, n):
        """作る箱の数から、段取りの有無と、あふれる時間を求める。"""
        minutes = item.minutes * item.lot * n + item.setup_minutes * (n > 0)
        return minutes, max(0, minutes - room)

    @cache
    def best(t, have, parts):
        if t == data.days:
            return 0 if have >= a.finish and parts >= b.finish else None
        found = None
        for n in range(top // a.lot + 1):
            left = parts - ratio * a.lot * n
            if left < 0:
                break
            over_a = cost(a, data.capacity["組立"][t], n)[1]
            if over_a and relax != RELAX[0]:
                break
            for cut in range(data.demand["製品"][t] + 1 if relax == RELAX[1] else 1):
                rest = have + a.lot * n - data.demand["製品"][t] + cut
                if rest < 0:
                    continue
                for m in range(top // b.lot + 1):
                    over_b = cost(b, data.capacity["加工"][t], m)[1]
                    if over_b and relax != RELAX[0]:
                        break
                    for bought in range(top + 1 if relax == RELAX[2] else 1):
                        stock = left + b.lot * m + bought
                        after = best(t + 1, min(rest, 12), min(stock, 24))
                        if after is None:
                            continue
                        if relax:
                            now = {RELAX[0]: over_a + over_b, RELAX[1]: cut, RELAX[2]: bought}[
                                relax
                            ]
                        else:
                            now = a.setup_yen * (n > 0) + b.setup_yen * (m > 0)
                            now += a.holding * rest + b.holding * stock
                        if found is None or now + after < found:
                            found = now + after
        return found

    return best(0, a.start, b.start)


def test_small_case_by_hand():
    """10、10、40個の需要。1日目に20個、3日目に40個作り、220円。"""
    found = solve(single())
    # 段取り2回で200円。10個を1日持ち越して20円。
    assert found.value == pytest.approx(220)
    assert found.make == {("製品", 0): 20, ("製品", 2): 40}
    # 1日30個までなら、3日目の40個のうち10個を先に作る。200 + 2×(20+10) = 260。
    assert solve(single(room=30)).value == pytest.approx(260)


def test_two_stage_case_by_hand():
    """部品を足した小例。製品だけ見て決めると660円、全体で決めると640円。"""
    items = {
        "製品": Item("組立", 1, 0, 100, 2, 0, 0, 1),
        "部品": Item("加工", 1, 0, 300, 1, 0, 0, 1),
    }
    room = {"組立": (1000,) * 4, "加工": (1000,) * 4}
    data = Data(items, {("部品", "製品"): 1}, {"製品": (0, 10, 10, 40)}, room)
    # 製品は20個と40個で220円。部品は前日に60個作り、300 + 60 + 40 + 40 = 440円。
    now, _ = stagewise(data)
    assert now == {("製品", 1): 20, ("製品", 3): 40, ("部品", 0): 60}
    assert audit(data, now)["value"] == pytest.approx(660)
    # 製品を60個まとめると280円。部品は1日持つだけで、300 + 60 = 360円。
    found = solve(data)
    assert found.make == {("製品", 1): 60, ("部品", 0): 60}
    assert found.value == pytest.approx(640)


@pytest.mark.parametrize("seed", range(60))
def test_matches_dynamic_programming(seed):
    """小さな条件で、動的計画法と一致する。強い式を足しても、答えは変わらない。"""
    data = pair(random.Random(seed))
    answer = dynamic(data)
    for strong in (True, False):
        found = solve(data, strong=strong)
        assert found.status == ("実行不能" if answer is None else "最適")
        if answer is not None:
            checked = audit(data, found.make)
            assert found.value == pytest.approx(answer) == pytest.approx(checked["value"])
            assert not checked["problems"]


def test_diagnosis_matches_dynamic_programming():
    """緩める量の最小値が、動的計画法と一致し、返した量で計画が立つ。"""
    count = 0
    for seed in range(60):
        data = pair(random.Random(seed))
        if dynamic(data) is not None:
            continue
        count += 1
        report = diagnose(data)
        assert "ありません" in report.message() and "未確定" not in report.needs.values()
        for name in RELAX:
            answer, need = dynamic(data, name), report.needs[name]
            assert (need is None) == (answer is None)
            if need:
                assert need[0] == pytest.approx(answer)
    assert count >= 10


def test_relaxed_plans_pass_audit():
    """基本条件を厳しくしたとき、緩めた条件の計画が検算に合格する。"""
    base = read_data()
    data = replace(base, demand={p: tuple(2 * n for n in v) for p, v in base.demand.items()})
    assert solve(data).status == "実行不能"
    over = solve(data, relax=RELAX[0])
    room = {
        k: tuple(v + over.detail.get((k, t), 0) for t, v in enumerate(row))
        for k, row in data.capacity.items()
    }
    cut = solve(data, relax=RELAX[1])
    kept = {
        p: tuple(n - round(cut.detail.get((p, t), 0)) for t, n in enumerate(row))
        for p, row in data.demand.items()
    }
    if over.make:
        assert not audit(replace(data, capacity=room), over.make)["problems"]
    assert not audit(replace(data, demand=kept), cut.make)["problems"]
    buy = solve(data, relax=RELAX[2])
    if buy.make:
        amount = {key: round(v) for key, v in buy.detail.items()}
        assert not audit(data, buy.make, amount)["problems"]


def test_net_requirements():
    """部品の必要な量に、親の在庫に組み込まれた分と、1日早めることが入る。"""
    items = {
        "製品": Item("組立", 1, 0, 1, 1, 3, 0, 1),
        "部品": Item("加工", 1, 0, 1, 1, 4, 0, 1),
    }
    room = {"組立": (99,) * 3, "加工": (99,) * 3}
    data = Data(items, {("部品", "製品"): 2}, {"製品": (2, 2, 5)}, room)
    # 製品は3個あるので、2日目に1個、3日目に5個足りない。
    assert {t: n for t, n in data.net()["製品"].items() if n} == {1: 1, 2: 5}
    # 部品は1日早く、親1個に2個ずつ要る。計画の前日までに4個、1日目に4個、2日目に10個。
    # 手元は、製品に組み込まれた分も数えて 4 + 2×3 = 10個なので、2日目までに8個作る。
    assert {t: n for t, n in data.due()["部品"].items() if n} == {-1: 4, 0: 4, 1: 10}
    assert {t: n for t, n in data.net()["部品"].items() if n} == {1: 8}


def test_strong_bound():
    """強い式は、整数の条件を外したときの値を上げ、最適値は超えない。"""
    data = read_data()
    best = solve(data).value
    weak, strong = (solve(data, strong=s, continuous=True).value for s in (False, True))
    assert weak < strong <= best + 1e-6


def test_base_case():
    """基本条件で、提案が要望を守り、工程ごとに決めるより安い。"""
    data = read_data()
    found, (now, failed) = solve(data), stagewise(data)
    checked, current = audit(data, found.make), audit(data, now)
    assert found.status == "最適" and failed is None
    assert not checked["problems"] and not current["problems"]
    assert checked["value"] == pytest.approx(found.value)
    assert found.value < current["value"]


def test_limits_are_inclusive():
    """作業時間も、最後の在庫も、ちょうどまで使える。"""
    assert solve(single((30,), 30)).status == "最適"
    assert solve(single((30,), 29)).status == "実行不能"
    item = replace(single().items["製品"], finish=5)
    assert solve(replace(single((30,), 35), items={"製品": item})).status == "最適"
    assert solve(replace(single((30,), 34), items={"製品": item})).status == "実行不能"


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("items.csv", "ラック,組立,5.0", "ラック,組立,0"),
        ("items.csv", "ラック,組立", "ラック,溶接"),
        ("items.csv", "天板・大,プレス", "天板・小,プレス"),
        ("items.csv", "lot_pcs", "lot"),
        ("bom.csv", "脚,塗装脚,1", "脚,塗装脚,0"),
        ("bom.csv", "脚,塗装脚,1", "塗装脚,脚,1\n脚,塗装脚,1"),
        ("bom.csv", "塗装天板・小,ラック", "棚板,ラック"),
        ("demand.csv", "台車・小,30", "台車・小,-30"),
        ("capacity.csv", "組立,480", "組立,2000"),
        ("settings.json", "10", "10.5"),
        ("settings.json", "10", "11"),
    ],
)
def test_bad_input(tmp_path, name, old, new):
    """不備のある入力を、求解の前に止める。"""
    for file in ("items.csv", "bom.csv", "demand.csv", "capacity.csv", "settings.json"):
        shutil.copy(ROOT / file, tmp_path / file)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert old in text
    (tmp_path / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_empty_input():
    """品目がなければ、止める。"""
    with pytest.raises(ValueError):
        check(replace(single(), items={}))
