"""条件を変えて、結果・実行不能・計算時間を検証する。"""

import json
import platform
import random
import statistics
import sys
import time
from dataclasses import replace

import pandas as pd
import scipy

from .diagnose import RELAX, diagnose
from .rule import current_rule
from .solver import (
    ROOT,
    SINK,
    SOURCE,
    Arc,
    Data,
    audit,
    build_network,
    min_cost_flow,
    read_data,
    solve,
)

SEED = 20261227


def scaled(data, demand=1.0, outside=1.0, own=1.0, outside_kyen=None, overtime_add=0):
    """需要、倉庫、費用を変えた入力を作る。

    Parameters
    ----------
    data : Data
        元の入力。
    demand, outside, own : float
        需要、外部倉庫の枠、自社倉庫の広さの倍率。
    outside_kyen : int, optional
        外部倉庫の費用（千円/ロット・週）。
    overtime_add : int
        残業の費用に加える額（千円/ロット）。

    Returns
    -------
    Data
        変えた入力。
    """
    houses = {
        w: {
            **h,
            "outside_lots": round(h["outside_lots"] * outside),
            "own_lots": round(h["own_lots"] * own),
            "outside_kyen": h["outside_kyen"] if outside_kyen is None else outside_kyen,
        }
        for w, h in data.warehouses.items()
    }
    return replace(
        data,
        demand={k: round(v * demand) for k, v in data.demand.items()},
        warehouses=houses,
        overtime_kyen={p: c + overtime_add for p, c in data.overtime_kyen.items()},
    )


def change(data, rng):
    """1件分の条件を乱数で変える。

    Parameters
    ----------
    data : Data
        基本条件。
    rng : random.Random
        乱数。

    Returns
    -------
    tuple of (Data, dict)
        入力と、変えた値。
    """
    level = rng.uniform(0.85, 1.15)
    outside = rng.choice([0, 0.5, 1, 1.5])
    stock = rng.uniform(0.5, 1.2)
    data = scaled(data, 1, outside)
    houses = {
        w: {**h, "initial_lots": round(h["initial_lots"] * stock)}
        for w, h in data.warehouses.items()
    }
    demand = {k: round(v * level * rng.uniform(0.85, 1.15)) for k, v in data.demand.items()}
    tables = [dict(data.regular), dict(data.overtime), dict(data.minimum)]
    stop = ""
    if rng.random() < 0.3:
        key = (rng.choice(list(data.regular_kyen)), rng.choice(list(data.periods)))
        for table in tables:
            table[key] //= 2
        stop = f"{key[0]} 第{key[1]}週"
    changed = replace(
        data,
        demand=demand,
        warehouses=houses,
        regular=tables[0],
        overtime=tables[1],
        minimum=tables[2],
    )
    return changed, {
        "demand_level": round(level, 3),
        "outside_scale": outside,
        "stock_scale": round(stock, 3),
        "stop": stop,
    }


def scenarios(data, count=200):
    """乱数で変えた条件ごとに、提案・現行ルール・診断を記録する。"""
    rng, table = random.Random(SEED), []
    for number in range(count):
        case, note = change(data, rng)
        started = time.perf_counter()
        found, arcs = solve(case)
        reason = diagnose(case) if found.status == "実行不能" else None
        response = time.perf_counter() - started
        row = {"scenario": number, **note, "demand_lots": sum(case.demand.values())}
        row |= {"status": found.status, "cost_kyen": found.cost_kyen}
        row |= {"solve_seconds": found.seconds, "response_seconds": response}
        flow, missing = current_rule(case)
        row["rule_missing_lots"] = sum(missing.values())
        checked = audit(case, arcs, flow)
        row["rule_cost_kyen"] = None if checked["problems"] else checked["cost_kyen"]
        if found.status == "最適":
            checked = audit(case, arcs, found.flow)
            row["audit_ok"] = not checked["problems"] and checked["cost_kyen"] == found.cost_kyen
        if reason:
            row |= {"short_lots": reason.cause.lots, "surplus_lots": reason.surplus}
            row["proof_ok"] = bool(reason.surplus) or (
                reason.cause.needed - reason.cause.available == reason.cause.lots
            )
            row |= {f"need_{name}": need.lots for name, need in reason.need.items()}
        table.append(row)
    return table


def grid(data):
    """需要の倍率と外部倉庫の枠を組み合わせて変える。"""
    table = []
    for demand in (0.9, 0.95, 1.0, 1.05, 1.1, 1.15):
        for outside in (0, 0.5, 1, 1.5, 2, 3):
            found, _ = solve(scaled(data, demand, outside))
            table.append(
                {"demand": demand, "outside": outside, "status": found.status, "cost_kyen": found.cost_kyen}
            )
    return table


def changes(data):
    """費用や広さを一つずつ変え、費用と計画の中身を記録する。"""
    cases = [("外部倉庫の費用", v, scaled(data, outside_kyen=v)) for v in (12, 20, 30, 45, 60, 90)]
    cases += [("残業の追加費用", v, scaled(data, overtime_add=v)) for v in (-250, -150, 0, 150, 300)]
    cases += [("自社倉庫の広さ", v, scaled(data, own=v)) for v in (0.75, 1.0, 1.25, 1.5, 2.0)]
    table = []
    for name, value, case in cases:
        found, arcs = solve(case)
        total = {}
        for a, x in zip(arcs, found.flow, strict=False):
            total[a.kind] = total.get(a.kind, 0) + x
        table.append(
            {
                "change": name,
                "value": value,
                "status": found.status,
                "cost_kyen": found.cost_kyen,
                "overtime_lots": total.get("残業生産"),
                "outside_lot_weeks": total.get("外部倉庫"),
            }
        )
    return table


def value(data):
    """双対変数が示す1ロットの価値と、実際に1ロット増やしたときの減り方を比べる。"""
    arcs, need = build_network(data)
    found = min_cost_flow(arcs, need)
    table = []
    for e, a in enumerate(arcs):
        if a.kind == "使わない能力":
            continue
        actual = 0
        if found.saving[e] > 0:
            more = list(arcs)
            more[e] = replace(a, upper=a.upper + 1)
            actual = found.cost_kyen - min_cost_flow(more, need).cost_kyen
        table.append(
            {
                "kind": a.kind,
                "place": a.place,
                "week": a.week,
                "used": found.flow[e],
                "upper": a.upper,
                "saving_kyen": round(found.saving[e], 6),
                "actual_kyen": actual,
            }
        )
    return table


def safety(data, count=300, spread=0.2):
    """安全在庫の量を変え、需要が外れたときに届かない量を調べる。

    生産と幹線輸送は計画どおりに行い、地域への配送と在庫だけを、実際の需要に
    合わせて決め直す。全期間の需要を知ってから決め直すので、実際より有利になる。
    """
    rng = random.Random(SEED)
    draws = [
        {k: round(v * rng.uniform(1 - spread, 1 + spread)) for k, v in data.demand.items()}
        for _ in range(count)
    ]
    table = []
    for level in (0, 0.5, 1, 1.5, 2, 3):
        houses = {
            w: {**h, "safety_lots": round(h["safety_lots"] * level)}
            for w, h in data.warehouses.items()
        }
        case = replace(data, warehouses=houses)
        found, _ = solve(case)
        row = {
            "safety_scale": level,
            "safety_lots": sum(h["safety_lots"] for h in houses.values()),
            "status": found.status,
            "cost_kyen": found.cost_kyen,
        }
        if found.status == "最適":
            fixed, need = build_network(case)
            for e, a in enumerate(fixed):
                if a.kind in ("通常生産", "残業生産", "幹線輸送"):
                    fixed[e] = replace(a, lower=found.flow[e], upper=found.flow[e], cost=0)
                else:
                    fixed[e] = replace(a, lower=0, cost=0)
            count_fixed, free = len(fixed), -need[SOURCE]
            extra = [Arc(SOURCE, (r, t), 0, free, 1, "不足", r, t) for r, t in data.demand]
            extra += [
                Arc((w, t), SINK, 0, free, 0, "余り", w, t)
                for w in houses
                for t in data.periods
            ]
            short = []
            for demand in draws:
                changed = {**need, **demand}
                changed[SINK] = 0
                changed[SINK] = -sum(changed.values())
                real = min_cost_flow(fixed + extra, changed)
                lots = sum(real.flow[count_fixed : count_fixed + len(data.demand)])
                short.append(lots / sum(demand.values()))
            row["short_percent"] = round(100 * statistics.mean(short), 3)
            row["kept_percent"] = 100 * sum(s == 0 for s in short) / count
        table.append(row)
    return table


def large(plants, houses, regions, weeks, rng):
    """規模の検証用に、解のある大きな入力を作る。

    Parameters
    ----------
    plants, houses, regions, weeks : int
        工場、倉庫、地域、週の数。
    rng : random.Random
        乱数。

    Returns
    -------
    Data
        各地域に近い倉庫を3か所まで割り当てた入力。
    """
    p_names = [f"工場{i}" for i in range(plants)]
    w_names = [f"倉庫{i}" for i in range(houses)]
    r_names = [f"地域{i}" for i in range(regions)]
    demand = {
        (r, t): rng.randint(5, 15) + (10 if t % 52 in range(10, 18) else 0)
        for r in r_names
        for t in range(1, weeks + 1)
    }
    mean = sum(demand.values()) / weeks
    lanes = {(p, w): (rng.randint(50, 300), round(mean), 0) for p in p_names for w in w_names}
    for number, r in enumerate(r_names):
        near = {w_names[number % houses], *rng.sample(w_names, min(2, houses))}
        lanes |= {(w, r): (rng.randint(30, 200), 40, 0) for w in near}
    house = {
        "own_lots": round(2 * mean / houses),
        "own_kyen": 12,
        "outside_lots": round(4 * mean / houses),
        "outside_kyen": 30,
        "initial_lots": round(mean / houses),
        "arriving_lots": 0,
        "safety_lots": round(0.2 * mean / houses),
        "final_lots": round(0.5 * mean / houses),
    }
    keys = [(p, t) for p in p_names for t in range(1, weeks + 1)]
    return Data(
        weeks=tuple(str(t) for t in range(weeks)),
        regular_kyen={p: rng.randint(0, 100) for p in p_names},
        overtime_kyen={p: rng.randint(300, 400) for p in p_names},
        regular=dict.fromkeys(keys, round(1.1 * mean / plants)),
        overtime=dict.fromkeys(keys, round(0.4 * mean / plants)),
        minimum=dict.fromkeys(keys, round(0.3 * mean / plants)),
        lanes=lanes,
        warehouses={w: dict(house) for w in w_names},
        demand=demand,
    )


def scaling(data):
    """工場・倉庫・地域・週の数を増やし、求解時間を測る。"""
    table = []
    for size in ((2, 3, 6, 16), (2, 3, 6, 52), (3, 6, 20, 52), (5, 10, 47, 52), (5, 20, 100, 52), (8, 30, 200, 52)):
        for sample in range(3):
            case = large(*size, random.Random(SEED + sample))
            started = time.perf_counter()
            found, arcs = solve(case)
            table.append(
                {
                    "plants": size[0],
                    "warehouses": size[1],
                    "regions": size[2],
                    "weeks": size[3],
                    "arcs": len(arcs),
                    "sample": sample,
                    "status": found.status,
                    "solve_seconds": found.seconds,
                    "response_seconds": time.perf_counter() - started,
                }
            )
    return table


PARTS = {f.__name__: f for f in (scenarios, grid, changes, value, safety, scaling)}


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
        table.to_csv(
            ROOT / f"output/evaluation_{name}.csv",
            index=False,
            encoding="utf-8-sig",
            lineterminator="\n",
        )
        print(name, len(table), "件", round(time.perf_counter() - started, 1), "秒")
    environment = {
        "python": platform.python_version(),
        "scipy": scipy.__version__,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "seed": SEED,
        "relax": list(RELAX),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
