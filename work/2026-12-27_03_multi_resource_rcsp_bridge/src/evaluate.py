"""条件を変えて繰り返し解き、計算時間・結果・実行不能を検証する。"""

import csv
import json
import os
import platform
import random
from collections import defaultdict
from dataclasses import dataclass, replace
from math import ceil
from time import perf_counter

import gurobipy as gp
from gurobipy import GRB

from .build_data import build
from .diagnose import KINDS, diagnose
from .labels import solve_labels
from .solver import (
    ROOT,
    Bridge,
    Work,
    audit,
    build_arcs,
    build_model,
    consumption,
    read_data,
    repairs,
    solve,
)

SEED = 20261227


@dataclass(frozen=True)
class Scenario:
    """年に一度の見直しで変わる条件。値は基本条件に対する倍率。"""

    id: int
    inspection: tuple[int, ...]
    price: float
    budget: float
    staff: float
    closure: float
    co2: float


def make_scenarios(count=100, bridges=20, seed=SEED):
    """再現できる乱数で、点検結果・物価・上限が変わった条件を作る。

    Parameters
    ----------
    count : int
        作る件数。
    bridges : int
        橋の数。
    seed : int
        乱数の種。

    Returns
    -------
    list of Scenario
        点検による残り年数の修正は−2〜+1年、物価は1〜1.25倍、各上限は
        0.85〜1.35倍。分布は演習用の仮定で、実績ではない。
    """
    rng = random.Random(seed)
    return [
        Scenario(
            n,
            tuple(rng.choices([-2, -1, 0, 1], [1, 3, 5, 1], k=bridges)),
            round(rng.uniform(1, 1.25), 2),
            *(round(rng.uniform(0.85, 1.35), 2) for _ in range(4)),
        )
        for n in range(1, count + 1)
    ]


def scale_limits(limits, **rates):
    """資源の種類ごとに、上限へ倍率を掛けて切り捨てる。

    Parameters
    ----------
    limits : dict
        資源の (種類, 年度) から上限への対応。
    **rates
        種類から倍率への対応。書かない種類は変えない。

    Returns
    -------
    dict
        変更後の上限。
    """
    return {r: int(v * rates.get(r[0], 1) + 1e-9) for r, v in limits.items()}


def apply_scenario(bridges, works, limits, case):
    """点検結果、物価、上限の変化を入力に反映する。

    Parameters
    ----------
    bridges : list of Bridge
        基本の橋。
    works : list of Work
        基本の工法。
    limits : dict
        基本の上限。
    case : Scenario
        今回の条件。

    Returns
    -------
    tuple of (list of Bridge, list of Work, dict)
        残り年数は1以上に保ち、費用は切り上げる。
    """
    return (
        [
            replace(b, years_left=max(1, b.years_left + d))
            for b, d in zip(bridges, case.inspection, strict=True)
        ],
        raise_price(works, case.price),
        scale_limits(
            limits, 予算=case.budget, 職員=case.staff, 規制=case.closure, CO2=case.co2
        ),
    )


def raise_price(works, rate):
    """工法の費用に倍率を掛けて切り上げる。

    Parameters
    ----------
    works : list of Work
        元の工法。
    rate : float
        倍率。

    Returns
    -------
    list of Work
        費用を変えた工法。
    """
    return [replace(w, cost_myen=ceil(w.cost_myen * rate - 1e-9)) for w in works]


def rule_plan(bridges, works, limits, years=10):
    """現行ルール。残り5年以下になった橋を、優先順に直していく。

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
    list of tuple of (str, int, Work)
        橋、年度、工法。重要な橋、残り年数の短い橋の順に、使える工法の
        うち、残っている上限に収まる最も安いものを選ぶ。なければ翌年度に
        回す。
    """
    options = defaultdict(list)
    for work in sorted(works, key=lambda w: w.cost_myen):
        options[work.bridge_id].append(work)
    left = {b.id: b.years_left for b in bridges}
    rest = dict(limits)
    chosen = []
    for year in range(1, years + 1):
        waiting = [b for b in bridges if 1 <= left[b.id] <= 5]
        for bridge in sorted(waiting, key=lambda b: (-b.important, left[b.id])):
            for work in options[bridge.id]:
                if not work.min_left <= left[bridge.id] <= work.max_left:
                    continue
                need = dict(consumption(work, year))
                if any(rest.get(r, v) < v for r, v in need.items()):
                    continue
                for r, v in need.items():
                    if r in rest:
                        rest[r] -= v
                left[bridge.id] += work.gain_years
                chosen.append((bridge.id, year, work))
                break
        left = {code: value - 1 for code, value in left.items()}
    return chosen


def run_scenarios(scenarios):
    """各条件を解き、現行ルールと実行不能の診断を付ける。

    Parameters
    ----------
    scenarios : list of Scenario
        検証する条件。

    Returns
    -------
    list of dict
        条件ごとの結果。response_ms は条件の反映から診断までの時間。

    Raises
    ------
    ValueError
        計画が制約を破る、または診断と食い違う場合。
    """
    base = read_data()
    result = []
    for case in scenarios:
        began = perf_counter()
        data = apply_scenario(*base, case)
        found = solve(*data)
        reason = diagnose(*data) if found.status == "実行不能" else None
        ended = perf_counter()

        if reason and reason.status == "計画可能":
            raise ValueError(f"条件{case.id}の診断が求解結果と一致しません")
        if found.arcs:
            checked = audit(data[0], repairs(found), data[2])
            if checked["over"] or checked["closed"] or checked["short"]:
                raise ValueError(f"条件{case.id}の計画が制約を破っています")
            if checked["cost_myen"] != found.cost_myen:
                raise ValueError(f"条件{case.id}の費用が検算と一致しません")
        rule = audit(data[0], rule_plan(*data), data[2])
        extra = reason.extra if reason else {}
        result.append(
            {
                "id": case.id,
                "worse_bridges": sum(d < 0 for d in case.inspection),
                "price": case.price,
                "budget": case.budget,
                "staff": case.staff,
                "closure": case.closure,
                "co2": case.co2,
                "status": found.status,
                "cost_myen": found.cost_myen,
                "reason": reason.status if reason else "",
                "alone": " ".join(reason.alone) if reason else "",
                "conflict": " ".join(
                    f"{kind}{year or ''}" for kind, year in reason.conflict
                )
                if reason
                else "",
                **{
                    f"extra_{kind}": sum(extra[kind].values())
                    if extra.get(kind) is not None
                    else None
                    for kind in KINDS
                },
                "rule_cost_myen": rule["cost_myen"],
                "rule_closed": len(rule["closed"]),
                "rule_short": len(rule["short"]),
                "solve_ms": round(found.seconds * 1000, 1),
                "response_ms": round((ended - began) * 1000, 1),
            }
        )
    return result


def run_grid():
    """予算と職員の上限を格子状に変え、最小費用を調べる。

    Returns
    -------
    list of dict
        各組の最小費用。計画できなければ None。
    """
    bridges, works, limits = read_data()
    result = []
    for staff in range(80, 161, 10):
        for budget in range(80, 161, 10):
            changed = {
                r: {"予算": budget, "職員": staff}.get(r[0], v)
                for r, v in limits.items()
            }
            found = solve(bridges, works, changed)
            result.append(
                {
                    "budget": budget,
                    "staff": staff,
                    "status": found.status,
                    "cost_myen": found.cost_myen,
                }
            )
    return result


def run_drivers():
    """上限の種類ごとに、少し緩める・外すと費用がどれだけ下がるかを調べる。

    Returns
    -------
    list of dict
        基本条件からの費用の減少（百万円）。
    """
    bridges, works, limits = read_data()
    before = solve(bridges, works, limits).cost_myen
    result = []
    for kind in KINDS:
        for change, changed in {
            "10%緩める": scale_limits(limits, **{kind: 1.1}),
            "外す": {r: v for r, v in limits.items() if r[0] != kind},
        }.items():
            cost = solve(bridges, works, changed).cost_myen
            result.append({"kind": kind, "change": change, "saving": before - cost})
    return result


def run_changes():
    """物価の上昇と点検結果の悪化が、費用と実行可能性に与える影響を調べる。

    Returns
    -------
    list of dict
        変化と大きさごとの最小費用。計画できなければ None と、予算だけを
        増やす場合の必要額。
    """
    bridges, works, limits = read_data()
    cases = [
        ("物価の倍率", rate, bridges, raise_price(works, rate))
        for rate in (1, 1.05, 1.1, 1.15, 1.2, 1.25, 1.3)
    ]
    order = random.Random(SEED).sample(range(len(bridges)), len(bridges))
    for count in (0, 2, 4, 6, 8, 10, 12):
        worse = set(order[:count])
        changed = [
            replace(b, years_left=max(1, b.years_left - 2)) if n in worse else b
            for n, b in enumerate(bridges)
        ]
        cases.append(("残り年数が2年縮む橋の数", count, changed, works))
    result = []
    for change, value, now, prices in cases:
        found = solve(now, prices, limits)
        need = 0
        if found.status == "実行不能":
            extra = diagnose(now, prices, limits).extra.get("予算")
            need = None if extra is None else sum(extra.values())
        result.append(
            {
                "change": change,
                "value": value,
                "cost_myen": found.cost_myen,
                "extra_budget": need,
            }
        )
    return result


def resource_order(limits):
    """資源を増やす実験で、加える順番を決める。

    Parameters
    ----------
    limits : dict
        資源の上限。

    Returns
    -------
    list of tuple of (str, int)
        各種類を一つずつ加えた後、年度順に予算と職員を加える順。
    """
    first = [("予算", 1), ("職員", 1), ("規制", 0), ("CO2", 0)]
    return first + sorted((r for r in limits if r not in first), key=lambda r: r[1])


def run_resources(counts=(0, 1, 2, 3, 4, 5, 6, 8, 12, 17, 22), time_limit_s=5):
    """資源の種類を増やし、動的計画法と Gurobi の計算時間を測る。

    Parameters
    ----------
    counts : iterable of int
        資源の種類の数。
    time_limit_s : float
        動的計画法の制限時間（秒）。

    Returns
    -------
    list of dict
        種類の数ごとの時間、残った状態の数、費用。

    Raises
    ------
    ValueError
        両方が最適と判定したのに費用が違う場合。
    """
    bridges, works, limits = read_data()
    arcs = build_arcs(bridges, works)
    order = resource_order(limits)
    result = []
    for count in counts:
        chosen = {r: limits[r] for r in order[:count]}
        table = solve_labels(arcs, chosen, time_limit_s)
        found = solve(bridges, works, chosen)
        if table["status"] == "最適" and table["cost_myen"] != found.cost_myen:
            raise ValueError(f"資源{count}種で費用が一致しません")
        result.append(
            {
                "resources": count,
                "dp_status": table["status"],
                "dp_seconds": round(table["seconds"], 4),
                "dp_widest": table["widest"],
                "dp_finished": table["finished"],
                "status": found.status,
                "seconds": round(found.seconds, 4),
                "cost_myen": found.cost_myen,
            }
        )
    return result


def smallest_rate(bridges, works, limits, years=10):
    """予算と職員の上限を何倍にすれば計画できるかを、0.01刻みで求める。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    works : list of Work
        橋ごとの工法。
    limits : dict
        元の上限。
    years : int
        計画年数。

    Returns
    -------
    float
        計画できる最小の倍率。上限を増やして不可能になることはないので、
        二分探索で求める。

    Raises
    ------
    TimeoutError
        計画できるかを制限時間内に判定できない場合。
    """
    low, high = 0, 1000
    while high - low > 1:
        rate = (low + high) // 2
        changed = scale_limits(limits, 予算=rate / 100, 職員=rate / 100)
        found = solve(bridges, works, changed, years, gap=1)
        if found.cost_myen is not None:
            high = rate
        elif found.status == "実行不能":
            low = rate
        else:
            raise TimeoutError("制限時間内に判定できませんでした")
    return high / 100


def run_tightness(rates=(1, 1.02, 1.05, 1.1, 1.2, 1.5, 2), seeds=6):
    """上限の厳しさと計算時間、緩和問題との差の関係を調べる。

    Parameters
    ----------
    rates : iterable of float
        計画できる最小の上限に対する倍率。
    seeds : int
        データを作り直す回数。

    Returns
    -------
    list of dict
        倍率とデータごとの計算時間と、線形緩和との差（%）。規制と CO2 は
        課さない。
    """
    _, _, limits = read_data()
    yearly = {r: v for r, v in limits.items() if r[1]}
    result = []
    for seed in range(seeds):
        bridges, works = make_data(20, seed)
        least = smallest_rate(bridges, works, yearly)
        for rate in rates:
            changed = scale_limits(yearly, 予算=least * rate, 職員=least * rate)
            found = solve(bridges, works, changed, time_limit_s=10)
            relaxed, *_ = build_model(build_arcs(bridges, works), changed, linear=True)
            relaxed.optimize()
            gap = None
            if found.cost_myen and relaxed.Status == GRB.OPTIMAL:
                gap = round(100 * (1 - relaxed.ObjVal / found.cost_myen), 2)
            result.append(
                {
                    "rate": rate,
                    "seed": seed,
                    "status": found.status,
                    "seconds": round(found.seconds, 4),
                    "cost_myen": found.cost_myen,
                    "lp_gap_percent": gap,
                }
            )
    return result


def make_data(count, seed):
    """規模と乱数の種を変えた橋と工法を、求解用の型で作る。

    Parameters
    ----------
    count : int
        橋の数。
    seed : int
        乱数の種。

    Returns
    -------
    tuple of (list of Bridge, list of Work)
        架空のデータ。
    """
    bridges, works = build(count, seed)
    return [Bridge(**b) for b in bridges], [Work(**w) for w in works]


def run_scaling(counts=(5, 10, 15, 20, 25), seeds=5):
    """橋の数を変え、変数の数と計算時間を調べる。

    Parameters
    ----------
    counts : iterable of int
        橋の数。制限版ライセンスの2,000変数に収まる範囲とする。
    seeds : int
        データを作り直す回数。

    Returns
    -------
    list of dict
        橋の数とデータごとの変数の数と計算時間。予算と職員の上限は、
        計画できる最小の値の1.1倍とする。
    """
    _, _, limits = read_data()
    yearly = {r: v for r, v in limits.items() if r[1]}
    result = []
    for count in counts:
        for seed in range(seeds):
            bridges, works = make_data(count, seed)
            arcs = build_arcs(bridges, works)
            if len(arcs) > 2000:
                continue
            rate = smallest_rate(bridges, works, yearly) * 1.1
            found = solve(
                bridges,
                works,
                scale_limits(yearly, 予算=rate, 職員=rate),
                time_limit_s=10,
            )
            result.append(
                {
                    "bridges": count,
                    "seed": seed,
                    "variables": len(arcs),
                    "status": found.status,
                    "seconds": round(found.seconds, 4),
                }
            )
    return result


def save(name, rows):
    """検証結果を output/ に CSV で保存する。

    Parameters
    ----------
    name : str
        ファイル名の識別部分。
    rows : list of dict
        保存する行。
    """
    path = ROOT / f"output/evaluation_{name}.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run():
    """全検証を順に実行し、結果と実行環境を保存する。"""
    solve(*read_data())
    for name, action in {
        "scenarios": lambda: run_scenarios(make_scenarios()),
        "grid": run_grid,
        "drivers": run_drivers,
        "changes": run_changes,
        "resources": run_resources,
        "tightness": run_tightness,
        "scaling": run_scaling,
    }.items():
        began = perf_counter()
        save(name, action())
        print(f"{name}: {perf_counter() - began:.1f}秒", flush=True)
    environment = {
        "seed": SEED,
        "python": platform.python_version(),
        "gurobi": ".".join(map(str, gp.gurobi.version())),
        "license": "gurobipy 付属の制限版（2,000変数・2,000制約まで）",
        "os": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def count_paths(arcs):
    """始点から終点までの経路の数を数える。

    Parameters
    ----------
    arcs : list of Arc
        solver.build_arcs の戻り値。

    Returns
    -------
    int
        資源の上限を考える前の、計画の総数。
    """
    ways = defaultdict(int)
    ways[max(a.head for a in arcs)] = 1
    for arc in sorted(arcs, key=lambda a: a.tail, reverse=True):
        ways[arc.tail] += ways[arc.head]
    return ways[min(a.tail for a in arcs)]


if __name__ == "__main__":
    run()
