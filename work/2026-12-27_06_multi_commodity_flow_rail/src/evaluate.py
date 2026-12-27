"""条件を変えて、結果・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from dataclasses import replace

import gurobipy
import pandas as pd

from .diagnose import diagnose
from .rule import current_rule
from .solver import RELAX, ROOT, WAGON, Data, audit, build_model, read_data, solve

SEED = 20261227


def scaled(data, level=1.0, trucks=None, closed=None, rng=None):
    """荷物の量、トラックの台数、不通の区間を変えた入力を作る。

    Parameters
    ----------
    data : Data
        元の入力。
    level : float
        個数の倍率。
    trucks : int, optional
        使えるトラックの台数。
    closed : tuple of str, optional
        両方向とも不通にする区間。
    rng : random.Random, optional
        与えると、荷物ごとに0.8〜1.2倍をさらに掛ける。

    Returns
    -------
    Data
        変えた入力。
    """
    shipments = {
        k: (*v[:3], max(1, round(v[3] * level * (rng.uniform(0.8, 1.2) if rng else 1))), v[4])
        for k, v in data.shipments.items()
    }
    rail = {
        a: (yen, 0 if closed and set(a) == set(closed) else slots)
        for a, (yen, slots) in data.rail.items()
    }
    limit = data.trucks if trucks is None else trucks
    return replace(data, shipments=shipments, rail=rail, trucks=limit)


def segments(data):
    """向きを区別しない区間の一覧を返す。"""
    return list(dict.fromkeys(tuple(sorted(a)) for a in data.rail))


def scenarios(data, count=200):
    """乱数で変えた条件ごとに、提案・現行ルール・診断を記録する。"""
    rng, table = random.Random(SEED), []
    for number in range(count):
        level, trucks = rng.uniform(0.75, 1.15), rng.choice([18, 24, 30, 36])
        closed = rng.choice(segments(data)) if rng.random() < 0.3 else None
        case = scaled(data, level, trucks, closed, rng)
        started = time.perf_counter()
        found = solve(case)
        reason = diagnose(case) if found.status == "実行不能" else None
        response = time.perf_counter() - started
        row = {
            "scenario": number,
            "level": round(level, 3),
            "trucks": trucks,
            "closed": "–".join(closed) if closed else "",
            "status": found.status,
            "cost_yen": found.cost_yen,
            "solve_seconds": found.seconds,
            "response_seconds": response,
        }
        rail, truck, missing = current_rule(case)
        row["rule_missing"] = sum(missing.values())
        row["rule_cost_yen"] = None if missing else audit(case, rail, truck)["cost_yen"]
        if found.rail:
            checked = audit(case, found.rail, found.truck)
            row["audit_ok"] = (
                not checked["problems"]
                and not checked["missing"]
                and checked["cost_yen"] == found.cost_yen
            )
            loose = solve(case, linear=True)
            row["lp_cost_yen"] = loose.cost_yen
            values = [*loose.rail.values(), *(v for pair in loose.truck.values() for v in pair)]
            row["lp_fractional"] = sum(abs(v - round(v)) > 1e-6 for v in values)
        if reason:
            for name in RELAX:
                need = reason.need[name]
                row[f"need_{name}"] = sum(need.extra.values()) if need.status == "最適" else None
                row[f"status_{name}"] = need.status
        table.append(row)
    return table


def grid(data):
    """荷物の量とトラックの台数を組み合わせて変える。"""
    return [
        {"level": level, "trucks": trucks, "status": f.status, "cost_yen": f.cost_yen}
        for level in (0.8, 0.9, 1.0, 1.1, 1.2)
        for trucks in (12, 18, 24, 30, 40, 60)
        for f in [solve(scaled(data, level, trucks))]
    ]


def closures(data):
    """区間を一つずつ不通にし、必要なトラックの台数と費用を求める。"""
    table = []
    for segment in [None, *segments(data)]:
        case = scaled(data, closed=segment)
        least = solve(case, "トラックを増やす")
        # 台数の制限を外したときの最小費用。
        free = solve(scaled(data, trucks=10**4, closed=segment))
        table.append(
            {
                "closed": "–".join(segment) if segment else "なし",
                "status": solve(case).status,
                "trucks_needed_over_limit": sum(least.extra.values()),
                "free_cost_yen": free.cost_yen,
                "free_trucks": sum(t for _, t in free.truck.values()),
            }
        )
    return table


def value(data):
    """区間ごとに貨車1両分の枠を足し、減る費用を求める。"""
    before = solve(data).cost_yen
    table = []
    for a, (yen, slots) in data.rail.items():
        found = solve(replace(data, rail={**data.rail, a: (yen, slots + WAGON)}))
        table.append({"arc": "→".join(a), "slots": slots, "saving_yen": before - found.cost_yen})
    more = solve(replace(data, trucks=data.trucks + 1))
    table.append({"arc": "トラック1台", "slots": 0, "saving_yen": before - more.cost_yen})
    return table


def scaling(data):
    """荷物の種類の数を増やし、求解時間を測る。"""
    table, names = [], data.stations
    truck = {(v[0], v[1]): v[4] for v in data.shipments.values()}
    far = max(truck.values())
    for count in (12, 24, 36, 48, 60):
        for sample in range(5):
            rng = random.Random(SEED + sample)
            shipments = {}
            for k in range(count):
                origin, destination = rng.sample(names, 2)
                kind = rng.choice(list(data.slots))
                yen = truck.get((origin, destination), round(far * rng.uniform(0.4, 1)))
                shipments[f"S{k:03}"] = (origin, destination, kind, rng.randint(2, 6), yen)
            rail = {a: (yen, round(slots * count / 24)) for a, (yen, slots) in data.rail.items()}
            case = Data(rail, shipments, data.slots, data.per_truck, 10**4)
            model = build_model(case)[0]
            model.update()
            found = solve(case)
            table.append(
                {
                    "shipments": count,
                    "variables": model.NumVars,
                    "constraints": model.NumConstrs,
                    "sample": sample,
                    "status": found.status,
                    "solve_seconds": found.seconds,
                }
            )
    return table


PARTS = {f.__name__: f for f in (scenarios, grid, closures, value, scaling)}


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
        "seed": SEED,
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
