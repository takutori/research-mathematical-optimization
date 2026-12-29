"""条件を変えて、費用・見積もりのずれ・積み残し・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .diagnose import diagnose
from .solver import (
    KINDS,
    ROOT,
    SYMMETRY,
    Item,
    audit,
    by_hand,
    fits,
    read_data,
    solve,
    total,
)

SEED = 20261229
WORKERS = 6


def with_vehicle(data, name, **changes):
    """車種 name だけを作り直す。"""
    vehicles = tuple(replace(v, **changes) if v.name == name else v for v in data.vehicles)
    return replace(data, vehicles=vehicles)


def times(data, kind, percent):
    """種類 kind の量を、どの荷物も percent % にする。端数は切り上げる。"""

    def change(item):
        amounts = list(item.amounts)
        amounts[kind] = -(-amounts[kind] * percent // 100)
        return replace(item, amounts=tuple(amounts))

    return replace(data, items=tuple(change(item) for item in data.items))


CHANGES = {
    "体積の使える割合": lambda d, v: replace(d, fill=v),
    "10t車の費用": lambda d, v: with_vehicle(d, "10t車", cost=v),
    "10t車の台数": lambda d, v: with_vehicle(d, "10t車", count=v),
    "荷物の重さ": lambda d, v: times(d, 0, v),
    "荷物の体積": lambda d, v: times(d, 1, v),
}
LEVELS = {
    "体積の使える割合": (60, 65, 70, 75, 80, 85, 90, 95, 100),
    "10t車の費用": range(40000, 110001, 10000),
    "10t車の台数": (0, 1, 2, 3),
    "荷物の重さ": (50, 75, 90, 100, 110, 125, 150),
    "荷物の体積": (50, 75, 90, 100, 110, 125, 150),
}


def outcome(data):
    """解いた結果に、検算、車の内訳、今のやり方を並べる。"""
    found = solve(data)
    row = {"status": found.status, "cost": found.cost, "seconds": found.seconds}
    if found.loads:
        row["audit_ok"] = not audit(data, found.loads, found.left)
        for v in data.vehicles:
            row[v.name] = sum(name.name == v.name for name, _ in found.loads)
        for k, name in enumerate(KINDS):
            used = sum(total(data, chosen)[k] for _, chosen in found.loads)
            row[f"use_{name}"] = 100 * used / sum(data.limit(v)[k] for v, _ in found.loads)
    loads, left = by_hand(data)
    row["hand_left"] = len(left)
    row["hand_cost"] = None if left else sum(v.cost for v, _ in loads)
    return row


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    return {"factor": factor, "level": level} | outcome(CHANGES[factor](read_data(), level))


def random_items(rng, count):
    """重くて小さい荷物、軽くてかさばる荷物、ばら積みの荷物を、乱数で混ぜて作る。"""
    items = []
    for k in range(count):
        kind = rng.choice(("重い", "かさばる", "ばら積み"))
        if kind == "重い":
            pallets = rng.randint(1, 3)
            amounts = (rng.randrange(400, 901, 10) * pallets, rng.randint(8, 18) * pallets)
        elif kind == "かさばる":
            pallets = rng.randint(1, 4)
            amounts = (rng.randrange(60, 201, 10) * pallets, rng.randint(18, 26) * pallets)
        else:
            pallets = 0
            amounts = (rng.randrange(50, 501, 10), rng.randint(40, 125))
        items.append(Item(f"荷物{k + 1}", (*amounts, pallets)))
    return tuple(items)


def condition(number):
    """乱数で作った1日の荷物を解き、積み切れなければ原因を調べる。"""
    rng = random.Random(SEED + number)
    data = replace(read_data(), items=random_items(rng, rng.randint(16, 36)))
    row = {"scenario": number, "items": len(data.items)}
    started = time.perf_counter()
    result = outcome(data)
    report = diagnose(data) if result["status"] == "実行不能" else None
    row |= {"response_seconds": time.perf_counter() - started} | result
    if report:
        row |= {f"extra_{k}": v for k, v in report.extra.items()}
        row |= {"left": len(report.left), "left_status": report.later.status}
        row["causes"] = " / ".join(report.causes)
        row["left_ok"] = not audit(data, report.later.loads, report.later.left)
    return row


def ignoring(kinds):
    """一部の種類だけを見て計画を立てたとき、残りの種類で何が起きるかを調べる。"""
    data = read_data()
    found = solve(data, kinds=kinds)
    return {
        "watched": "、".join(KINDS[k] for k in kinds),
        "cost": found.cost,
        "vehicles": " ".join(v.name for v, _ in found.loads),
        "problems": " / ".join(audit(data, found.loads, found.left)),
    }


def drift(width):
    """重さと体積が、荷物ごとに独立に ±width% ずれたとき、上限を超える車が出る割合を調べる。"""
    data, rng, count = read_data(), random.Random(SEED), 2000
    plans = {
        "提案": solve(data).loads,
        "5%の余裕": solve(times(times(data, 0, 105), 1, 105)).loads,
        "今のやり方": by_hand(data)[0],
    }
    bad = {(name, k): 0 for name in plans for k in (0, 1)}
    for _ in range(count):
        items = tuple(
            replace(
                item,
                amounts=(
                    item.amounts[0] * rng.uniform(1 - width / 100, 1 + width / 100),
                    item.amounts[1] * rng.uniform(1 - width / 100, 1 + width / 100),
                    item.amounts[2],
                ),
            )
            for item in data.items
        )
        real = replace(data, items=items)
        for name, loads in plans.items():
            for k in (0, 1):
                bad[name, k] += any(not fits(real, v, chosen, (k,)) for v, chosen in loads)
    row = {"width": width}
    for name, loads in plans.items():
        row[f"cost_{name}"] = sum(v.cost for v, _ in loads)
        for k in (0, 1):
            row[f"over_{KINDS[k]}_{name}"] = bad[name, k] / count
    return row


TROUBLES = {
    "10t車が2台とも車検で使えない": lambda d: with_vehicle(d, "10t車", count=0),
    "10t車が1台、4t車が1台、2t車が3台で、体積は80%まで": lambda d: replace(
        with_vehicle(with_vehicle(d, "10t車", count=1), "4t車", count=1), fill=80
    ),
    "10t車が1台、4t車が2台で、2t車がない": lambda d: with_vehicle(
        with_vehicle(with_vehicle(d, "10t車", count=1), "4t車", count=2), "2t車", count=0
    ),
    "14トンの機械が1つ増える": lambda d: replace(
        d, items=(*d.items, Item("大型機械", (14000, 90, 4)))
    ),
}


def trouble(name):
    """積み切れなくなりそうな条件を診断する。"""
    report = diagnose(TROUBLES[name](read_data()))
    row = {"case": name, "status": report.status, "causes": " / ".join(report.causes)}
    row |= {f"extra_{k}": v for k, v in report.extra.items()}
    if report.later:
        row |= {"left": " ".join(report.left), "left_cost": report.later.cost}
    return row


def scaling(item):
    """荷物と車を増やし、求解時間と、整数の条件を外した下界を測る。"""
    count, sample = item
    rng = random.Random(SEED + 1000 * count + sample)
    base = read_data()
    more = tuple(replace(v, count=-(-count // 7)) for v in base.vehicles)
    data = replace(base, items=random_items(rng, count), vehicles=more)
    row = {"items": count, "cars": len(data.fleet()), "sample": sample}
    found = solve(data, limit_s=20)
    row |= {"status": found.status, "seconds": found.seconds, "cost": found.cost}
    return row | {"nodes": found.nodes, "relaxed": solve(data, continuous=True).bound}


def symmetry(item):
    """車種を4t車だけにして、対称性を減らす式の効き目を、節点の数で比べる。

    Gurobi の助けがあるときと、切ったときの両方を測る。
    """
    count, sample = item
    base, rng = read_data(), random.Random(SEED + 1000 * count + sample)
    items = random_items(rng, count)
    car = next(v for v in base.vehicles if v.name == "4t車")
    data = replace(base, items=items, vehicles=(replace(car, count=count // 2),))
    row = {"items": count, "sample": sample}
    for plain in (False, True):
        for name in SYMMETRY:
            found = solve(data, symmetry=name, limit_s=10, plain=plain)
            head = f"{'素' if plain else '通常'}_{name}"
            row |= {f"{head}_status": found.status, f"{head}_nodes": found.nodes}
            row |= {f"{head}_seconds": found.seconds, f"{head}_cost": found.cost}
    return row


JOBS = {
    "scaling": (scaling, [(n, k) for n in (10, 15, 20, 25, 30, 35, 40) for k in range(3)]),
    "symmetry": (symmetry, [(n, k) for n in (8, 10, 12, 14) for k in range(3)]),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "ignoring": (ignoring, ((0,), (1,), (2,), (0, 1), (0, 2), (1, 2), (0, 1, 2))),
    "drift": (drift, (0, 2, 5, 10, 20)),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(100)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    for name in sys.argv[1:] or list(JOBS):
        work, items = JOBS[name]
        if name in ("scaling", "symmetry"):
            # 時間は、この検証の中の他の計算と重ならないように、一つずつ測る。
            rows = [work(item) for item in items]
        else:
            with ProcessPoolExecutor(WORKERS) as pool:
                rows = list(pool.map(work, items))
        path = ROOT / f"output/evaluation_{name}.csv"
        pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    record = {
        "seed": SEED,
        "workers": WORKERS,
        "python": sys.version.split()[0],
        "gurobi": ".".join(map(str, gurobipy.gurobi.version())),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "note": "別の計算が同時に動いていた可能性がある",
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
