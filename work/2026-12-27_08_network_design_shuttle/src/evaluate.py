"""条件を変えて、結果・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from dataclasses import replace
from itertools import pairwise

import gurobipy
import pandas as pd

from .diagnose import diagnose
from .rule import current_rule
from .solver import RELAX, ROOT, Data, audit, build_model, read_data, solve

SEED = 20261227


def scaled(data, level=1.0, rng=None, spread=0.2, closed=None, **change):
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
    """1条件を解き、費用と便数を行にする。"""
    found = solve(case)
    checked = audit(case, found.trips, found.flow) if found.trips else None
    trips = sum(found.trips.values()) if checked else None
    return {
        **note,
        "status": found.status,
        "cost_yen": found.cost_yen,
        "trips": trips,
        "moved": checked["moved"] if checked else None,
        "load_percent": 100 * sum(checked["load"].values()) / (case.size * trips) if checked else None,
    }


def scenarios(data, count=200):
    """乱数で変えた条件ごとに、提案・現行ルール・診断を記録する。"""
    rng, table = random.Random(SEED), []
    for number in range(count):
        level = rng.uniform(0.7, 1.15)
        closed = rng.choice(list(data.lanes)) if rng.random() < 0.2 else None
        case = scaled(data, level, rng, closed=closed)
        started = time.perf_counter()
        found = solve(case, time_limit_s=10)
        reason = diagnose(case) if found.status == "実行不能" else None
        response = time.perf_counter() - started
        ruled = audit(case, *(plan := current_rule(case)))
        row = {
            "scenario": number,
            "pallets": sum(case.demand.values()),
            "closed": "–".join(closed) if closed else "",
            "status": found.status,
            "cost_yen": found.cost_yen,
            "bound": found.bound,
            "solve_seconds": found.seconds,
            "response_seconds": response,
            "rule_cost_yen": ruled["cost_yen"],
            "rule_trips": sum(plan[0].values()),
            "rule_ok": not ruled["problems"] and not ruled["missing"],
        }
        if found.trips:
            checked = audit(case, found.trips, found.flow)
            row["audit_ok"] = not checked["problems"] and not checked["missing"]
            row["trips"] = sum(found.trips.values())
            row["lp_cost_yen"] = solve(case, linear=True).cost_yen
        if reason:
            row["cause_lanes"] = bool(reason.unreachable)
            row["cause_trips"] = reason.least_trips is not None and reason.least_trips > case.trips
            row["cause_arrivals"] = reason.blocked
            for name in RELAX:
                need = reason.need[name]
                row[f"need_{name}"] = sum(need.extra.values()) if need.status == "最適" else None
                row[f"status_{name}"] = need.status
        table.append(row)
    return table


def grid(data):
    """荷物の量と便の上限を組み合わせて変える。"""
    return [
        record(scaled(data, level, trips=trips), level=level, trip_limit=trips)
        for level in (0.7, 0.8, 0.9, 1.0, 1.1)
        for trips in (28, 32, 36, 40, 44, 60)
    ]


def handling(data):
    """積み替えの費用を変え、まとめ方の変化を調べる。上限は外す。"""
    free = replace(data, trips=999, arrivals=dict.fromkeys(data.arrivals, 999))
    return [
        record(replace(free, handling=yen), handling_yen=yen)
        for yen in (0, 250, 500, 1000, 2000, 4000)
    ]


def sizes(data):
    """1便に積める枚数と費用を変える。費用の倍率は演習用の仮定。"""
    free = replace(data, trips=999, arrivals=dict.fromkeys(data.arrivals, 999))
    return [
        record(
            replace(free, size=size, lanes={a: round(c * rate) for a, c in data.lanes.items()}),
            size=size,
            cost_rate=rate,
        )
        for size, rate in ((8, 0.7), (16, 1.0), (24, 1.25))
    ]


def large(plants, warehouses, rng):
    """規模の検証用に、平面に散らばる拠点の入力を作る。

    Parameters
    ----------
    plants, warehouses : int
        工場と倉庫の数。
    rng : random.Random
        乱数。

    Returns
    -------
    Data
        上限に余裕のある入力。区間は、近い順に3つの倉庫へつなぐ。
    """
    names = [f"工場{n}" for n in range(plants)] + [f"倉庫{n}" for n in range(warehouses)]
    place = {n: (rng.uniform(0, 900), rng.uniform(0, 400)) for n in names}
    ends = names[plants:]

    def yen(i, j):
        return round(25000 + 260 * sum((a - b) ** 2 for a, b in zip(place[i], place[j], strict=True)) ** 0.5)

    lanes = {}
    for i in names:
        for j in sorted((j for j in ends if j != i), key=lambda j: yen(i, j))[:3]:
            lanes[i, j] = yen(i, j)
            if i in ends:
                lanes[j, i] = yen(i, j)
    # 倉庫を一列につなぎ、どこへも行けるようにする。
    order = sorted(ends, key=lambda j: place[j])
    for i, j in pairwise(order):
        lanes[i, j] = lanes[j, i] = yen(i, j)
    demand = {(i, j): rng.randint(4, 40) for i in names[:plants] for j in ends}
    return Data(lanes, demand, 16, 500, 999, dict.fromkeys(ends, 999))


def scaling(data):
    """拠点の数を増やし、強い不等式の有無で求解時間を比べる。"""
    table = []
    for plants, warehouses in ((2, 6), (3, 6), (3, 8), (4, 8)):
        for sample in range(3):
            case = large(plants, warehouses, random.Random(SEED + sample))
            for strong in (True, False):
                model = build_model(case, strong=strong)[0]
                model.update()
                found = solve(case, time_limit_s=8, strong=strong)
                gap = 100 * (1 - found.bound / found.cost_yen) if found.trips else None
                table.append(
                    {
                        "plants": plants,
                        "warehouses": warehouses,
                        "shipments": plants * warehouses,
                        "sample": sample,
                        "strong": strong,
                        "variables": model.NumVars,
                        "constraints": model.NumConstrs,
                        "status": found.status,
                        "gap_percent": gap,
                        "solve_seconds": found.seconds,
                    }
                )
    return table


PARTS = {f.__name__: f for f in (scenarios, grid, handling, sizes, scaling)}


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
        "seed": SEED,
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
