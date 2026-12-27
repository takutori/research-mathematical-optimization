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
from .solver import RELAX, ROOT, Data, audit, build_model, read_data, solve

SEED = 20261227


def scaled(data, level=1.0, setup=1.0, least=None, products=None, capacity=None):
    """需要、切替の時間、最低ロット、工場の時間を変えた入力を作る。

    Parameters
    ----------
    data : Data
        元の入力。
    level, setup : float
        需要の倍率と、切替の時間と費用の倍率。
    least : int, optional
        最低ロット（枚）。
    products : dict, optional
        製品から、需要にさらに掛ける倍率への対応。
    capacity : dict, optional
        工場から、時間に掛ける倍率への対応。

    Returns
    -------
    Data
        変えた入力。
    """
    products, capacity = products or {}, capacity or {}
    return replace(
        data,
        demand={(i, k): round(d * level * products.get(k, 1)) for (i, k), d in data.demand.items()},
        lines={
            key: (a, round(b * setup), round(c * setup), m if least is None else least)
            for key, (a, b, c, m) in data.lines.items()
        },
        capacity={j: round(v * capacity.get(j, 1)) for j, v in data.capacity.items()},
    )


def scenarios(data, count=200):
    """乱数で変えた条件ごとに、提案・現行ルール・診断を記録する。"""
    rng, table = random.Random(SEED), []
    for number in range(count):
        level = rng.uniform(0.85, 1.15)
        products = {k: rng.uniform(0.75, 1.25) for k in data.products}
        stop = rng.choice(list(data.capacity)) if rng.random() < 0.2 else ""
        case = scaled(data, level, products=products, capacity={stop: 0.75} if stop else None)
        started = time.perf_counter()
        found = solve(case, time_limit_s=10)
        reason = diagnose(case) if found.status == "実行不能" else None
        row = {
            "scenario": number,
            "pallets": sum(case.demand.values()),
            "stop": stop,
            "status": found.status,
            "cost_yen": found.cost_yen,
            "bound": found.bound,
            "solve_seconds": found.seconds,
            "response_seconds": time.perf_counter() - started,
        }
        ship, missing = current_rule(case)
        row["rule_missing"] = sum(missing.values())
        row["rule_cost_yen"] = audit(case, ship)["cost_yen"]
        if found.ship:
            checked = audit(case, found.ship)
            row["audit_ok"] = not checked["problems"] and not checked["missing"]
            row["setups"] = len(checked["made"])
            row["lp_cost_yen"] = solve(case, linear=True).cost_yen
        if reason:
            row["cause_lot"] = bool(reason.small)
            row["cause_time"] = reason.time_short
            for name in RELAX:
                need = reason.need[name]
                row[f"need_{name}"] = sum(need.extra.values()) if need.status == "最適" else None
                row[f"status_{name}"] = need.status
        table.append(row)
    return table


def record(case, **note):
    """1条件を解き、費用と切替の回数を行にする。"""
    found = solve(case)
    made = audit(case, found.ship)["made"] if found.ship else {}
    setup = sum(case.lines[key][2] for key in made)
    return {
        **note,
        "status": found.status,
        "cost_yen": found.cost_yen,
        "setup_yen": setup if made else None,
        "freight_yen": found.cost_yen - setup if made else None,
        "setups": len(made) or None,
    }


def grid(data):
    """需要と切替時間の倍率を組み合わせて変える。"""
    return [
        record(scaled(data, level, setup), level=level, setup=setup)
        for level in (0.9, 1.0, 1.05, 1.1, 1.15, 1.2)
        for setup in (0, 0.5, 1, 1.5, 2)
    ]


def lots(data):
    """最低ロットを変え、費用と切替の回数を求める。

    需要が最低ロットより少ない製品は、需要の全部を最低ロットとする。
    """
    total = {k: sum(d for (_, q), d in data.demand.items() if q == k) for k in data.products}
    return [
        record(
            replace(
                data,
                lines={(j, k): (*line[:3], min(m, total[k])) for (j, k), line in data.lines.items()},
            ),
            min_pallets=m,
        )
        for m in (0, 100, 150, 200, 300, 400, 500, 600)
    ]


def value(data):
    """工場の時間を増やすか、作れる製品を増やしたときに減る費用を求める。

    新しく作れるようにする製品の時間、切替、最低ロットは、ほかの工場の中で最も悪い値を使う。
    """
    table = []
    for level in (1.0, 1.1):
        base = scaled(data, level)
        before = solve(base).cost_yen
        for j, limit in base.capacity.items():
            found = solve(replace(base, capacity={**base.capacity, j: limit + 600}))
            table.append(
                {
                    "level": level,
                    "change": f"{j}の時間を10時間増やす",
                    "saving_yen": before - found.cost_yen,
                }
            )
        for j in base.capacity:
            for k in base.products:
                if (j, k) not in base.lines:
                    known = [v for (_, q), v in base.lines.items() if q == k]
                    worst = tuple(map(max, zip(*known, strict=True)))
                    found = solve(replace(base, lines={**base.lines, (j, k): worst}))
                    table.append(
                        {
                            "level": level,
                            "change": f"{j}で{k}を作れるようにする",
                            "saving_yen": before - found.cost_yen,
                        }
                    )
    return table


def large(count, rng, data):
    """規模の検証用に、製品の数を変えた入力を作る。

    Parameters
    ----------
    count : int
        製品の数。
    rng : random.Random
        乱数。
    data : Data
        工場、地域、運賃の元にする入力。

    Returns
    -------
    Data
        解のある入力。時間の余裕は1割ほど。
    """
    share = {i: data.demand[i, "緑茶"] for i in data.regions}
    demand, lines, load = {}, {}, 0
    for n in range(count):
        k, size = f"製品{n:02}", rng.uniform(0.2, 1)
        for i in data.regions:
            demand[i, k] = round(share[i] * size)
        minutes, setup = rng.randint(7, 13), rng.randint(300, 1200)
        load += minutes * sum(demand[i, k] for i in data.regions) + 1.5 * setup
        for j in rng.sample(list(data.capacity), rng.randint(2, 3)):
            lines[j, k] = (minutes + rng.randint(0, 2), setup, setup * 500, 100)
    total = sum(data.capacity.values())
    capacity = {j: round(1.25 * load * v / total) for j, v in data.capacity.items()}
    return Data(demand, data.freight, lines, capacity)


def scaling(data):
    """製品の数を増やし、求解時間を測る。"""
    table = []
    for count in (8, 16, 24, 32, 48):
        for sample in range(4):
            case = large(count, random.Random(SEED + sample), data)
            model = build_model(case)[0]
            model.update()
            found = solve(case, time_limit_s=5)
            gap = 100 * (1 - found.bound / found.cost_yen) if found.ship else None
            table.append(
                {
                    "products": count,
                    "variables": model.NumVars,
                    "constraints": model.NumConstrs,
                    "sample": sample,
                    "status": found.status,
                    "gap_percent": gap,
                    "solve_seconds": found.seconds,
                }
            )
    return table


PARTS = {f.__name__: f for f in (scenarios, grid, lots, value, scaling)}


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
