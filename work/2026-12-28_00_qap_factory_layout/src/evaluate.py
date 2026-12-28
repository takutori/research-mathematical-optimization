"""条件を変えて、結果・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .build_data import change, grid
from .diagnose import diagnose
from .rule import current_rule
from .solver import RELAX, ROOT, audit, propose, read_data, solve
from .tabu import search

SEED = 20261228
# 1件が Gurobi の4スレッドを使うので、合計はコア数より少なくする。
WORKERS = 5


def scenario(number):
    """乱数で変えた一つの条件を解き、提案・現行ルール・診断を行にする。"""
    data = change(read_data(), random.Random(SEED + number))
    started = time.perf_counter()
    found = propose(data)
    reason = diagnose(data) if found.status == "実行不能" else None
    response = time.perf_counter() - started
    now, ruled = audit(data, data.current()), audit(data, current_rule(data))
    row = {
        "scenario": number,
        "max_moves": data.max_moves,
        "strong": sum(z.strong for z in data.zones.values()),
        "blocked": next((k for k, z in data.zones.items() if not z.usable), ""),
        "extra_apart": "と".join(data.apart[3]) if len(data.apart) > 3 else "",
        "status": found.status,
        "current": now["value"],
        "current_ok": not now["problems"],
        "rule": ruled["value"],
        "rule_ok": not ruled["problems"],
        "value": found.value,
        "bound": found.bound,
        "solve_seconds": found.seconds,
        "response_seconds": response,
    }
    if reason:
        row["causes"] = ";".join(reason.causes)
        for name, need in reason.needs.items():
            row[f"need_{name}"] = need[0] if isinstance(need, tuple) else need
    else:
        checked = audit(data, found.plan)
        row["audit_ok"] = not checked["problems"] and abs(checked["value"] - found.value) < 1e-6
        row["moved"] = len(checked["moved"])
        row["tabu"] = search(data, 5000).value
    return row


def moves(count):
    """動かせる台数を変えて、三つの方法を比べる。"""
    data = replace(read_data(), max_moves=count)
    found = propose(data)
    return {
        "max_moves": count,
        "status": found.status,
        "value": found.value,
        "moved": len(audit(data, found.plan)["moved"]),
        "rule": audit(data, current_rule(data))["value"],
        "tabu": search(data, 5000).value,
        "seconds": found.seconds,
    }


def investment(item):
    """床や決まりを一つだけ変え、最適値を求める。free は動かす台数の上限がないときの値。"""
    name, data = item
    free = propose(replace(data, max_moves=len(data.machines)))
    found = propose(data)
    return {"change": name, "status": found.status, "value": found.value, "free": free.value}


def investments():
    """床の補強、固定や離す決まりの解除を、一つずつ並べる。"""
    data = read_data()
    yield "今の条件", data
    for k, z in data.zones.items():
        if not z.strong:
            yield f"{k}の床を補強", replace(data, zones=data.zones | {k: replace(z, strong=True)})
    for i, it in data.machines.items():
        if it.fixed:
            free = data.machines | {i: replace(it, fixed=False)}
            yield f"{i}も動かせる", replace(data, machines=free)
    for pair in data.apart:
        rest = tuple(p for p in data.apart if p != pair)
        yield f"{'と'.join(pair)}が隣でもよい", replace(data, apart=rest)


def drift(number):
    """製品の量が見込みから外れたとき、基本条件の配置がどれだけ損かを調べる。"""
    data = read_data()
    plan = propose(data).plan
    rng = random.Random(SEED + number)
    spread = (0.1, 0.3, 0.5)[number % 3]
    products = {
        p: (pallets * rng.uniform(1 - spread, 1 + spread), route)
        for p, (pallets, route) in data.products.items()
    }
    actual = replace(data, products=products)
    return {
        "spread": spread,
        "sample": number // 3,
        "current": audit(actual, data.current())["value"],
        "planned": audit(actual, plan)["value"],
        "best": propose(actual).value,
    }


def mix(item):
    """一つの製品の量だけを大きく変え、基本条件の配置がどれだけ損かを調べる。"""
    name, times = item
    data = read_data()
    pallets, route = data.products[name]
    actual = replace(data, products=data.products | {name: (pallets * times, route)})
    planned = audit(actual, propose(data).plan)["value"]
    best = propose(actual).value
    return {"product": name, "times": times, "planned": planned, "best": best}


def trouble(item):
    """配置が作れなくなる代表的な条件を診断する。"""
    name, data = item
    found = propose(data)
    row = {"case": name, "status": found.status}
    if found.status == "実行不能":
        reason = diagnose(data)
        row["causes"] = ";".join(reason.causes)
        for relax, need in reason.needs.items():
            row[f"need_{relax}"] = need[0] if isinstance(need, tuple) else need
        row["message"] = reason.message()
    return row


def troubles():
    """診断を試す条件を並べる。"""
    data = read_data()
    zones = data.zones

    def weak(*names):
        return {k: replace(z, strong=z.strong and k not in names) for k, z in zones.items()}

    def blocked(*names):
        return {k: replace(z, usable=k not in names) for k, z in zones.items()}

    yield "B3の床が弱くなり、1台も動かせない", replace(data, zones=weak("B3"), max_moves=0)
    yield "床の強い区画が2つになる", replace(data, zones=weak("A2", "B4", "C5", "C6"))
    yield "塗装場のあるC3が使えない", replace(data, zones=blocked("C3"))
    yield "空きの2区画とB1が使えない", replace(data, zones=blocked("B6", "C4", "B1"))
    near = tuple(("塗装場", i) for i in ("溶接場", "プレス機", "検査室", "熱処理炉", "素材置場"))
    yield "塗装場の隣に5台を置けず、2台しか動かせない", replace(data, apart=near, max_moves=2)


SHAPES = {6: (3, 2), 9: (3, 3), 12: (4, 3), 16: (4, 4)}


def scaling(item):
    """要望のない工場で、設備の数と運搬の偏りを変えて難しさを比べる。"""
    size, dense, sample = item
    data = grid(random.Random(SEED + 100 * size + sample), *SHAPES[size], dense)
    alone = solve(data, time_limit_s=10)
    started = time.perf_counter()
    values = [search(data, 5000, seed).value for seed in range(5)]
    row = {
        "size": size,
        "dense": dense,
        "sample": sample,
        "pairs": len(data.flows()),
        "status": alone.status,
        "value": alone.value,
        "bound": alone.bound,
        "seconds": alone.seconds,
        "tabu": min(values),
        "tabu_worst": max(values),
        "tabu_seconds": (time.perf_counter() - started) / 5,
        "relaxed_cuts": solve(data, relaxed=True).value,
    }
    if size == 6:
        pairs = solve(data, form="pairs")
        row["pairs_value"], row["pairs_seconds"] = pairs.value, pairs.seconds
        row["relaxed_pairs"] = solve(data, form="pairs", relaxed=True).value
    return row


def tenure(item):
    """禁止する長さを変え、大きな工場で、見つけた運搬量を比べる。"""
    length, sample = item
    data = grid(random.Random(SEED + sample), 6, 5, True)
    values = [search(data, 5000, seed, length).value for seed in range(5)]
    return [
        {"tenure": length, "sample": sample, "seed": seed, "value": v}
        for seed, v in enumerate(values)
    ]


def main():
    """すべての検証を行い、結果を output/ に保存する。"""
    started = time.perf_counter()
    search(read_data(), 10)
    jobs = [(s, d, n) for s in SHAPES for d in (False, True) for n in range(5)]
    lengths = [(length, n) for n in range(5) for length in (0, 2, 5, 15, 30, 60, 120)]
    with ProcessPoolExecutor(WORKERS) as pool:
        tables = {
            "moves": list(pool.map(moves, range(14))),
            "investment": list(pool.map(investment, investments())),
            "scenarios": list(pool.map(scenario, range(200))),
            "trouble": list(pool.map(trouble, troubles())),
            "mix": list(
                pool.map(mix, [(p, n) for p in read_data().products for n in (0, 2, 3, 5, 10)])
            ),
            "drift": list(pool.map(drift, range(90))),
            "tenure": [row for rows in pool.map(tenure, lengths) for row in rows],
            "scaling": list(pool.map(scaling, jobs)),
        }
    for name, rows in tables.items():
        path = ROOT / f"output/evaluation_{name}.csv"
        pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    record = {
        "seed": SEED,
        "workers": WORKERS,
        "python": sys.version.split()[0],
        "gurobi": ".".join(map(str, gurobipy.gurobi.version())),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "relax": list(RELAX),
        "seconds": round(time.perf_counter() - started, 1),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
