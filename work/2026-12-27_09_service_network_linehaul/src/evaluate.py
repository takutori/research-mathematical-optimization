"""条件を変えて、結果・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import pairwise

import gurobipy
import pandas as pd

from .diagnose import diagnose
from .rule import current_rule
from .solver import RELAX, ROOT, Data, audit, build_model, reachable, read_data, solve

SEED = 20261227
WORKERS = 5


def scaled(data, level=1.0, rng=None, spread=0.3, closed=None, **change):
    """荷物の量と区間を変えた入力を作る。

    Parameters
    ----------
    data : Data
        元の入力。
    level : float
        荷物の量の倍率。
    rng : random.Random, optional
        渡すと、荷物ごとに倍率 1±spread を掛ける。
    spread : float
        荷物ごとの変動の幅。
    closed : tuple of str, optional
        両方向とも使えなくする区間。
    **change
        ほかに置き換える項目。

    Returns
    -------
    Data
        変えた入力。
    """
    demand = {
        k: round(b * level * (rng.uniform(1 - spread, 1 + spread) if rng else 1))
        for k, b in data.demand.items()
    }
    lanes = {a: c for a, c in data.lanes.items() if not closed or set(a) != set(closed)}
    return replace(data, demand=demand, lanes=lanes, **change)


def record(case, **note):
    """1条件を解き、費用、台数、積み替えの量を行にする。"""
    found = solve(case)
    checked = audit(case, found.table, found.trucks) if found.table else None
    trucks = sum(found.trucks.values()) if checked else None
    return {
        **note,
        "status": found.status,
        "cost_yen": found.cost_yen,
        "trucks": trucks,
        "moved": sum(checked["moved"].values()) if checked else None,
        "load_percent": 100 * sum(checked["load"].values()) / (case.size * trucks) if checked else None,
        "solve_seconds": found.seconds,
    }


def scenarios(data, count=200):
    """乱数で変えた条件ごとに、提案・現行ルール・診断を記録する。5件ずつ並行して解く。"""
    rng, cases = random.Random(SEED), []
    for number in range(count):
        level = rng.uniform(0.7, 1.2)
        closed = rng.choice(list(data.lanes)) if rng.random() < 0.2 else None
        cases.append((number, closed, scaled(data, level, rng, closed=closed)))
    with ProcessPoolExecutor(WORKERS) as pool:
        return list(pool.map(scenario, cases))


def scenario(item):
    """一つの条件を解き、提案・現行ルール・診断を行にする。"""
    number, closed, case = item
    started = time.perf_counter()
    found = solve(case, time_limit_s=10)
    reason = diagnose(case, time_limit_s=5) if found.status == "実行不能" else None
    response = time.perf_counter() - started
    chosen = current_rule(case)
    ruled = audit(case, *chosen)
    row = {
        "scenario": number,
        "boxes": sum(case.demand.values()),
        "closed": "–".join(closed) if closed else "",
        "status": found.status,
        "cost_yen": found.cost_yen,
        "bound": found.bound,
        "solve_seconds": found.seconds,
        "response_seconds": response,
        "rule_cost_yen": ruled["cost_yen"],
        "rule_trucks": sum(chosen[1].values()),
        "rule_delivers": len(ruled["paths"]) == sum(b > 0 for b in case.demand.values()),
        "rule_ok": not ruled["problems"],
    }
    if found.table:
        row["audit_ok"] = not audit(case, found.table, found.trucks)["problems"]
        row["trucks"] = sum(found.trucks.values())
        row["lp_cost_yen"] = solve(case, linear=True).cost_yen
        row["weak_lp_cost_yen"] = solve(case, linear=True, strong=False).cost_yen
    if reason:
        row["cause_lanes"] = bool(reason.unreachable)
        row["cause_trucks"] = (reason.least_trucks or 0) > case.trucks
        row["cause_capacity"] = reason.blocked
        for name in RELAX:
            need = reason.need[name]
            row[f"need_{name}"] = sum(need.extra.values()) if need.extra else None
            row[f"status_{name}"] = need.status
    return row


def grid(data):
    """荷物の量と台数の上限を組み合わせて変える。"""
    return [
        record(scaled(data, level, trucks=trucks), level=level, truck_limit=trucks)
        for level in (0.8, 0.9, 1.0, 1.1, 1.2)
        for trucks in (26, 30, 34, 38, 42, 50)
    ]


def transfers(data):
    """積み替えの回数の上限を変える。台数と能力の上限は外す。"""
    free = replace(data, trucks=999, capacity=dict.fromkeys(data.capacity, 999))
    return [record(replace(free, transfers=n), transfers=n) for n in (0, 1, 2, 3)]


def capacity(data):
    """すべての拠点の積み替えの能力を、同じ割合で変える。"""
    return [
        record(
            replace(data, capacity={i: round(v * rate) for i, v in data.capacity.items()}),
            capacity_rate=rate,
        )
        for rate in (0.4, 0.5, 0.6, 0.8, 1.0, 1.5)
    ]


def large(count, rng):
    """規模の検証用に、平面に散らばる拠点の入力を作る。

    Parameters
    ----------
    count : int
        拠点の数。
    rng : random.Random
        乱数。

    Returns
    -------
    Data
        台数と能力に上限のない入力。区間は、近い順に4つの拠点と、残りをつなぐ一列。
        積み替えの回数の上限は2回とし、届かない組があれば増やす。
    """
    nodes = [f"拠点{n}" for n in range(count)]
    place = {n: (rng.uniform(0, 900), rng.uniform(0, 400)) for n in nodes}
    weight = {n: rng.uniform(1, 6) for n in nodes}

    def yen(i, j):
        return round(15000 + 300 * sum((a - b) ** 2 for a, b in zip(place[i], place[j], strict=True)) ** 0.5)

    order = sorted(nodes, key=lambda n: place[n])
    pairs = {(i, j) for i in nodes for j in sorted(set(nodes) - {i}, key=lambda j: yen(i, j))[:4]}
    pairs |= set(pairwise(order))
    lanes = {a: yen(*a) for i in nodes for j in nodes for a in [(i, j)] if {a, (j, i)} & pairs}
    demand = {
        (i, j): max(1, round(0.6 * weight[i] * weight[j])) for i in nodes for j in nodes if i != j
    }
    unlimited = dict.fromkeys(nodes, 9999)
    case = Data(lanes, demand, 16, 400, 9999, 2, unlimited, dict.fromkeys(nodes, nodes[0]))
    while len(reachable(case)) < count * (count - 1):
        case = replace(case, transfers=case.transfers + 1)
    return case


def scaling(_, counts=(5, 6, 7, 8, 9), limit=10):
    """拠点の数を増やし、台数の下限の式の有無で比べる。5件ずつ並行して解く。"""
    cases = [
        (count, sample, strong, limit)
        for count in counts
        for sample in range(3)
        for strong in (True, False)
    ]
    with ProcessPoolExecutor(WORKERS) as pool:
        return list(pool.map(scale, cases))


def scale(item):
    """一つの規模の入力を解き、時間と、最適値との差の上限を行にする。"""
    count, sample, strong, limit = item
    case = large(count, random.Random(SEED + sample))
    model = build_model(case, strong=strong)[0]
    model.update()
    found = solve(case, time_limit_s=limit, strong=strong)
    return {
        "nodes": count,
        "sample": sample,
        "strong": strong,
        "transfers": case.transfers,
        "variables": model.NumVars,
        "constraints": model.NumConstrs,
        "status": found.status,
        "cost_yen": found.cost_yen,
        "gap_percent": 100 * (1 - found.bound / found.cost_yen) if found.table else None,
        "solve_seconds": found.seconds,
    }


PARTS = {f.__name__: f for f in (scenarios, grid, transfers, capacity, scaling)}


def main(names):
    """選んだ検証を順に行い、output/ に保存する。

    Parameters
    ----------
    names : list of str
        検証の名前。空なら全部。
    """
    data = read_data()
    (ROOT / "output").mkdir(exist_ok=True)
    for name in names or PARTS:
        started = time.perf_counter()
        table = pd.DataFrame(PARTS[name](data))
        path = ROOT / f"output/evaluation_{name}.csv"
        table.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\n")
        print(name, len(table), "件", round(time.perf_counter() - started, 1), "秒")
    environment = {
        "python": platform.python_version(),
        "gurobi": ".".join(map(str, gurobipy.gurobi.version())),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "threads": 4,
        "workers": WORKERS,
        "seed": SEED,
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
