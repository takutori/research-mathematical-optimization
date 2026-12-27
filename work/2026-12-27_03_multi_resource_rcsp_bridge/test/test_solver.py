"""求解・診断・現行ルールを、手計算と全列挙で確かめる。"""

from itertools import product

import pytest
from src.diagnose import diagnose
from src.evaluate import (
    apply_scenario,
    count_paths,
    make_data,
    make_scenarios,
    rule_plan,
    scale_limits,
)
from src.labels import solve_labels
from src.solver import (
    Bridge,
    Work,
    audit,
    build_arcs,
    build_model,
    read_data,
    repairs,
    solve,
)

# 問題文の小例。橋2本、2年間。
SMALL_BRIDGES = [Bridge("X", 50, 1, 2), Bridge("Y", 40, 0, 7)]
SMALL_WORKS = [
    Work("X", "本格補修", 1, 5, 20, 60, 50, 40, 60),
    Work("X", "新工法", 1, 10, 20, 70, 30, 24, 30),
    Work("Y", "予防補修", 6, 15, 8, 20, 25, 10, 15),
    Work("Y", "本格補修", 1, 5, 20, 50, 45, 30, 50),
]


def yearly(budget, staff):
    """2年間の予算と職員の上限を作る。

    Parameters
    ----------
    budget : int
        年度ごとの予算（百万円）。
    staff : int
        年度ごとの職員（人日）。

    Returns
    -------
    dict
        資源の上限。
    """
    return {(k, y): v for k, v in (("予算", budget), ("職員", staff)) for y in (1, 2)}


def enumerate_best(bridges, works, limits, years):
    """橋ごとの補修の組をすべて試し、制約を守る最小費用を求める。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    works : list of Work
        橋ごとの工法。
    limits : dict
        資源の上限。
    years : int
        計画年数。

    Returns
    -------
    int or None
        最小費用（百万円）。計画がなければ None。
    """
    options = []
    for bridge in bridges:
        own = [None, *(w for w in works if w.bridge_id == bridge.id)]
        good = []
        for picks in product(own, repeat=years):
            plan = [(bridge.id, y, w) for y, w in enumerate(picks, 1) if w]
            try:
                checked = audit([bridge], plan, {}, years)
            except ValueError:
                continue
            if not checked["closed"] and not checked["short"]:
                good.append(plan)
        options.append(good)
    costs = []
    for plans in product(*options):
        chosen = [row for plan in plans for row in plan]
        checked = audit(bridges, chosen, limits, years)
        if not checked["over"]:
            costs.append(checked["cost_myen"])
    return min(costs, default=None)


@pytest.mark.parametrize(
    ("budget", "staff", "cost"),
    [(80, 75, 80), (79, 75, 80), (80, 49, 90), (69, 49, None), (60, 50, 80)],
)
def test_small_case(budget, staff, cost):
    """小例の境界で、手計算と全列挙の両方に一致することを確かめる。

    Parameters
    ----------
    budget : int
        年度ごとの予算。
    staff : int
        年度ごとの職員。
    cost : int or None
        期待する費用。
    """
    limits = yearly(budget, staff)
    assert solve(SMALL_BRIDGES, SMALL_WORKS, limits, 2).cost_myen == cost
    assert enumerate_best(SMALL_BRIDGES, SMALL_WORKS, limits, 2) == cost


@pytest.mark.parametrize("seed", range(4))
def test_enumeration(seed):
    """乱数で作った橋4本・4年の計画を、全列挙と照合する。

    Parameters
    ----------
    seed : int
        乱数の種。
    """
    bridges, works = make_data(4, seed)
    limits = {(k, y): 90 for k in ("予算", "職員") for y in range(1, 5)}
    limits["規制", 0] = 150
    expected = enumerate_best(bridges, works, limits, 4)
    assert solve(bridges, works, limits, 4).cost_myen == expected
    table = solve_labels(build_arcs(bridges, works, 4), limits)
    assert table["cost_myen"] == expected


def test_base_plan_is_consistent():
    """基本条件の計画を1年ずつたどり、費用と制約を検算する。"""
    bridges, works, limits = read_data()
    found = solve(bridges, works, limits)
    checked = audit(bridges, repairs(found), limits)
    assert found.status == "最適"
    assert checked["cost_myen"] == found.cost_myen
    assert not checked["over"] and not checked["closed"] and not checked["short"]


def test_labels_match_gurobi():
    """資源が3種類のとき、動的計画法と Gurobi の費用が一致する。"""
    bridges, works, limits = read_data()
    chosen = {r: limits[r] for r in [("予算", 1), ("職員", 1), ("規制", 0)]}
    table = solve_labels(build_arcs(bridges, works), chosen, 30)
    assert table["cost_myen"] == solve(bridges, works, chosen).cost_myen


def test_diagnose():
    """矛盾する上限の組が極小で、緩和量が最小であることを確かめる。"""
    bridges, works, limits = read_data()
    assert diagnose(bridges, works, limits).status == "計画可能"
    tight = scale_limits(limits, 予算=0.85, 職員=0.85)
    found = diagnose(bridges, works, tight)
    assert found.status in ("単独不足", "組合せ不可")

    chosen = {r: tight[r] for r in found.conflict}
    assert solve(bridges, works, chosen).status == "実行不能"
    for resource in chosen:
        rest = {r: v for r, v in chosen.items() if r != resource}
        assert solve(bridges, works, rest).status == "最適"

    for kind, extra in found.extra.items():
        if extra is None:
            free = {r: v for r, v in tight.items() if r[0] != kind}
            assert solve(bridges, works, free).status == "実行不能"
        else:
            raised = {r: v + extra.get(r, 0) for r, v in tight.items()}
            assert solve(bridges, works, raised).status == "最適"


def test_smallest_relaxation():
    """小例で、必要な予算の追加が手計算と一致することを確かめる。"""
    found = diagnose(SMALL_BRIDGES, SMALL_WORKS, yearly(69, 49), 2)
    assert found.status == "組合せ不可"
    # X はどちらの年度でも直せるので、超過する年度は決まらない。
    assert sum(found.extra["予算"].values()) == 1
    assert sum(found.extra["職員"].values()) == 1
    alone = diagnose(SMALL_BRIDGES, SMALL_WORKS, yearly(59, 100), 2)
    assert alone.alone == ("予算",)


def test_no_method():
    """直す工法がない橋を、上限の不足と区別することを確かめる。"""
    works = [w for w in SMALL_WORKS if w.bridge_id != "X"]
    assert solve(SMALL_BRIDGES, works, {}, 2).status == "実行不能"
    assert diagnose(SMALL_BRIDGES, works, {}, 2).conflict == (("X", 0),)


def test_rule_plan():
    """現行ルールが上限を守り、残り5年以下の橋だけを直すことを確かめる。"""
    bridges, works, limits = read_data()
    checked = audit(bridges, rule_plan(bridges, works, limits), limits)
    assert not checked["over"]


def test_scenarios():
    """検証用の条件が再現でき、入力に反映されることを確かめる。"""
    assert make_scenarios(5) == make_scenarios(5)
    base = read_data()
    bridges, works, limits = apply_scenario(*base, make_scenarios(1)[0])
    assert all(b.years_left >= 1 for b in bridges)
    assert all(w.cost_myen >= b.cost_myen for w, b in zip(works, base[1], strict=True))
    assert limits.keys() == base[2].keys()


def test_model_size():
    """制限版ライセンスの2,000変数・2,000制約に収まることを確かめる。"""
    bridges, works, limits = read_data()
    arcs = build_arcs(bridges, works)
    model, x, _ = build_model(arcs, limits)
    model.update()
    assert len(x) <= 2000 and model.NumConstrs <= 2000
    assert count_paths(arcs) > 10**20


def test_invalid_input(tmp_path):
    """欠損と、一覧にない橋への工法を拒むことを確かめる。

    Parameters
    ----------
    tmp_path : Path
        一時フォルダ。
    """
    works = "bridge_id,method,min_left,max_left,gain_years,cost_myen,staff_days,"
    works += "closure_days,co2_t\n"
    (tmp_path / "limits.csv").write_text("kind,year,limit\n予算,1,5\n", "utf-8")
    (tmp_path / "works.csv").write_text(works + "Z,補修,1,5,8,1,1,1,1\n", "utf-8")
    bridges = "id,length_m,important,years_left\n"
    (tmp_path / "bridges.csv").write_text(bridges + "A,10,0,\n", "utf-8")
    with pytest.raises(ValueError, match="years_left"):
        read_data(tmp_path)
    (tmp_path / "bridges.csv").write_text(bridges + "A,10,0,3\n", "utf-8")
    with pytest.raises(ValueError, match="一覧にない"):
        read_data(tmp_path)
