"""発注のルールを、手計算と、モデルを使わない検算で確かめる。"""

import random
import shutil
from dataclasses import replace
from itertools import pairwise

import pytest

from src.diagnose import diagnose
from src.simulate import Current, cost, run
from src.solver import (
    AMOUNT,
    HORIZON,
    LEVEL,
    RELAX,
    ROOT,
    WEEK,
    Rule,
    Scenario,
    Settings,
    audit,
    candidates,
    read_data,
    rounded,
    scenarios,
    solve,
    stop_path,
)

# 保管1円、品切れ10円、納品1回5円。上限はどれもゆるい。
BASE = Settings(1, 10, 5, 100, 100, 6, 1.0, 1, 0.0, 1)


def flat(amount, stops=()):
    """毎日同じ需要のシナリオ。stops は仕入れが止まる日の番号。"""
    opened = tuple(int(t not in stops) for t in range(HORIZON))
    return Scenario((amount,) * HORIZON, (amount,) * WEEK, opened)


def sample(seed, count=6):
    """乱数で作った、小さなシナリオの組。"""
    rng = random.Random(seed)
    s = replace(BASE, stop_start=0.1, stop_mean=2)
    return [
        Scenario(
            tuple(rng.randint(0, 20) for _ in range(HORIZON)),
            tuple(rng.randint(0, 20) for _ in range(WEEK)),
            stop_path(HORIZON, s, rng),
        )
        for _ in range(count)
    ]


def test_constant_demand_by_hand():
    """需要が毎日10なら、毎日の納品で30円。週2回なら、保管は週に2×(20+10)=60円。"""
    every = solve([flat(10)], BASE, 0)
    assert every.value == pytest.approx(30) and len(every.rule.days) == 6
    twice = solve([flat(10)], BASE, 0, days=(0, 3))
    assert twice.parts["保管"] == pytest.approx(60)
    assert twice.parts["品切れ"] == pytest.approx(0)
    # 納品が1回100円なら、週1回（100+150）が、週2回（200+60）より安い。
    dear = solve([flat(10)], replace(BASE, delivery=100), 0)
    assert dear.value == pytest.approx(250) and len(dear.rule.days) == 1


def test_newsvendor_inside():
    """毎日届けてもらい、需要を見ずに決める水準は、新聞売り子の答えになる。"""
    futures = [flat(d) for d in (8, 9, 10, 11, 12)]
    s = replace(BASE, holding=100, shortage=300, delivery=0)
    found = solve(futures, s, 0, days=range(WEEK), start=0, finish=-1000)
    assert all(v == pytest.approx(11) for v in found.rule.base.values())


@pytest.mark.parametrize("kind", [LEVEL, AMOUNT])
@pytest.mark.parametrize("seed", range(8))
def test_audit_agrees(kind, seed):
    """モデルの費用が、モデルを使わない計算と一致し、要望を守る。"""
    futures, s = sample(seed), replace(BASE, max_days=2)
    found = solve(futures, s, 1, kind)
    checked = audit(futures, s, found.rule, found.start)
    assert found.status == "最適" and not checked["problems"]
    assert checked["value"] == pytest.approx(found.value, abs=1e-3)


@pytest.mark.parametrize("seed", range(6))
def test_no_better_rule_nearby(seed):
    """水準と係数を少し動かしても、要望を守ったまま安くはならない。"""
    futures, rng, days = sample(seed), random.Random(seed), (0, 2, 4)
    found = solve(futures, BASE, 1, days=days, start=20, finish=-1000)
    for _ in range(300):
        size = rng.choice([0.01, 0.1, 1])
        base = {k: v + rng.gauss(0, size) for k, v in found.rule.base.items()}
        slope = {a: v + rng.gauss(0, size / 10) for a, v in found.rule.slope.items()}
        checked = audit(futures, BASE, Rule(LEVEL, days, base, slope), 20)
        assert checked["problems"] or checked["value"] >= found.value - 1e-4


def test_more_information_helps_in_plan():
    """計画に使ったシナリオの上では、見る日数を増やすほど、費用は下がるか同じ。"""
    values = [solve(sample(1, 12), BASE, n, days=(0, 3)).value for n in range(4)]
    assert all(b <= a + 1e-6 for a, b in pairwise(values))


def test_stop_delivers_later():
    """止まっている間に頼んだ量は、再開した日にまとめて届く。不足は10と20で、2週間に30。"""
    rule = Rule(LEVEL, tuple(range(WEEK)), {k: 10 for k in range(WEEK)}, {})
    checked = audit([flat(10, stops=(1, 2))], BASE, rule, 0)
    assert checked["parts"]["品切れ"] == pytest.approx(10 * 30 / 2)
    assert checked["parts"]["保管"] == 0


def test_stops_raise_the_level():
    """止まることがあるなら、止まらないときより多く持つ。"""
    steady = [flat(10) for _ in range(4)]
    risky = [*steady[:3], flat(10, stops=(3, 4))]
    s = replace(BASE, shortage=50)
    calm, wary = (solve(x, s, 0, days=range(WEEK)).rule.base for x in (steady, risky))
    assert max(wary.values()) > max(calm.values())


def test_limits_are_inclusive():
    """冷凍庫もトラックも、ちょうどまで使える。1ケースでも足りなければ計画が立たない。"""
    s = replace(BASE, max_days=1, rate=0.0, truck=60, freezer=50)
    assert solve([flat(10)], s, 0).status == "最適"
    assert solve([flat(10)], replace(s, freezer=49), 0).status == "実行不能"
    assert solve([flat(10)], replace(s, truck=59), 0).status == "実行不能"


def test_diagnosis_is_smallest():
    """返した量だけ緩めると計画が立ち、それより少ないと立たない。"""
    s = replace(BASE, max_days=1, rate=0.0, truck=60, freezer=40)
    futures = [flat(10)]
    report = diagnose(futures, s, 0)
    assert report.needs[RELAX[0]] == pytest.approx(10)
    assert report.needs[RELAX[1]] is None and report.needs[RELAX[2]] == 1
    assert "ありません" in report.message()
    need = report.needs[RELAX[3]] / 100
    assert solve(futures, replace(s, rate=need + 1e-6), 0).status == "最適"
    assert solve(futures, replace(s, rate=need - 1e-3), 0).status == "実行不能"


def test_base_case():
    """基本条件で、要望を守り、費用が検算と一致する。計画は、使う週より後の記録を見ない。"""
    demand, s = read_data()
    futures = scenarios(demand, 78, s)
    assert futures == scenarios(demand[: 78 * WEEK], 78, s)
    found = solve(futures, s, 1)
    checked = audit(futures, s, found.rule, found.start)
    assert checked["value"] == pytest.approx(found.value, rel=1e-6) and not checked["problems"]
    assert len(candidates(s)) == 41


def test_simulation_conserves_goods():
    """初めの在庫と届いた量の合計は、需要と終わりの在庫の合計に等しい。"""
    demand, s = read_data()
    log = run(demand, s, Current(), 78, 8, 3, start=100)
    end = log["stock"].iloc[-1] - log["short"].iloc[-1]
    assert 100 + log["arrived"].sum() == log["demand"].sum() + end
    assert (log["order"] % s.lot == 0).all() and log["order"].between(0, s.truck).all()
    found = cost(log, s, Current.days)
    assert found["合計"] == pytest.approx(found["保管"] + found["品切れ"] + found["納品"])


def test_rounding():
    """5ケース単位に四捨五入し、0から上限までに収める。"""
    s = replace(BASE, lot=5, truck=22)
    assert [rounded(v, s) for v in (-3, 2.4, 2.5, 12, 99)] == [0, 0, 5, 10, 20]


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("demand.csv", ",火,", ",水,"),
        ("demand.csv", "demand_case", "cases"),
        ("settings.json", '"truck_case": 180', '"truck_case": -1'),
        ("settings.json", '"max_days": 3', '"max_days": 7'),
        ("settings.json", '"stop_start_rate": 0.02', '"stop_start_rate": 1.5'),
    ],
)
def test_bad_input(tmp_path, name, old, new):
    """不備のある入力を、求解の前に止める。"""
    for file in ("demand.csv", "settings.json"):
        shutil.copy(ROOT / file, tmp_path / file)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert old in text
    (tmp_path / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        read_data(tmp_path)
