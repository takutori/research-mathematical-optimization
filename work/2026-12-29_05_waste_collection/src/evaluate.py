"""台数・積載量・ごみの量を変えて、空走行・計算時間・実行不能を検証する。"""

import json
import math
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import networkx as nx
import pandas as pd

from .diagnose import RELAX, diagnose
from .solver import ROOT, Data, Road, audit, by_hand, minutes, read_data, route, solve

SEED = 20261229
WORKERS = 4


def scaled(data, rate):
    """ごみの量をすべて rate 倍にする。10kg単位に丸める。"""
    roads = tuple(replace(r, kg=round(r.kg * rate / 10) * 10) for r in data.roads)
    return replace(data, roads=roads)


def measure(data, limit_s=15):
    """一つの条件を解き、必要なら原因を調べ、検算と今のやり方の結果を並べる。"""
    started = time.perf_counter()
    found = solve(data, limit_s=limit_s)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {
        "total_kg": sum(r.kg for r in data.roads),
        "status": found.status,
        "empty_m": found.empty_m,
        "bound_m": found.bound,
        "aggregate_m": found.aggregate,
        "seconds": found.seconds,
        "response_seconds": time.perf_counter() - started,
    }
    if found.plans:
        plan = [route(data, *p) for p in found.plans]
        empty, loads, problems = audit(data, plan)
        times = [minutes(data, legs) for legs in plan if legs]
        row |= {
            "used": sum(bool(v) for v in loads),
            "audit_ok": not problems and empty == found.empty_m,
            "longest": max(times),
            "shortest": min(times),
        }
    if report:
        row |= {f"need_{k}": v for k, v in report.needs.items()}
        row["causes"] = " / ".join(report.causes)
    hand = by_hand(data)
    row["hand_trucks"] = len(hand)
    if all(data.roads[e].kg <= data.capacity for e in data.jobs):
        row["hand_m"] = audit(replace(data, trucks=len(hand)), hand)[0]
    return row


def fleet(item):
    """台数と積載量の組を変えて解く。"""
    trucks, capacity = item
    data = replace(read_data(), trucks=trucks, capacity=capacity)
    return {"trucks": trucks, "capacity": capacity} | measure(data)


def amount(percent):
    """ごみの量を、全部の道で同じ割合だけ変える。"""
    return {"percent": percent} | measure(scaled(read_data(), percent / 100))


def day(number):
    """道ごとの量が、基本の60%から140%の間で独立に変わる1日を解く。"""
    rng, base = random.Random(SEED + number), read_data()
    roads = tuple(replace(r, kg=round(r.kg * rng.uniform(0.6, 1.4) / 10) * 10) for r in base.roads)
    return {"scenario": number} | measure(replace(base, roads=roads))


def city(rng, width, height, trucks):
    """width×height の格子をくずした町を作る。7割の道にごみがあり、車は9割ほど埋まる。"""
    count = width * height
    spots = [
        (x + rng.uniform(-0.2, 0.2), y + rng.uniform(-0.2, 0.2))
        for y in range(height)
        for x in range(width)
    ]
    ends = [(i, i + 1) for i in range(count) if (i + 1) % width]
    ends += [(i, i + width) for i in range(count - width)]
    roads = tuple(
        Road(
            a,
            b,
            round(1000 * math.dist(spots[a], spots[b])),
            rng.randrange(200, 900, 10) if rng.random() < 0.7 else 0,
        )
        for a, b in ends
    )
    capacity = math.ceil(sum(r.kg for r in roads) / trucks / 0.9 / 10) * 10
    places = tuple((f"地点{i + 1}", *p) for i, p in enumerate(spots))
    return Data(places, roads, 0, trucks, capacity, 25, 6)


def scaling(item):
    """町の大きさと台数を変えて、時間を測る。"""
    (width, height), trucks, sample = item
    data = city(random.Random(f"{SEED}-{width}-{height}-{trucks}-{sample}"), width, height, trucks)
    row = {"places": width * height, "roads": len(data.roads), "jobs": len(data.jobs)}
    return row | {"trucks": trucks, "sample": sample} | measure(data, limit_s=8)


def heavier(data, name, kg):
    """名前で指定した道の量を kg にする。"""
    roads = tuple(
        replace(r, kg=kg if data.name(e) == name else r.kg) for e, r in enumerate(data.roads)
    )
    return replace(data, roads=roads)


TROUBLES = {
    "本町-駅前のごみが3,200kgになる": lambda d: heavier(d, "本町-駅前", 3200),
    "全部の道の量が1.1倍になる": lambda d: scaled(d, 1.1),
    "車が1台故障して2台になる": lambda d: replace(d, trucks=2),
    "1,450kg積みの車6台で集める": lambda d: replace(d, trucks=6, capacity=1450),
}


def trouble(name):
    """集めきれなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    row = {"case": name} | measure(data)
    if row["status"] == "実行不能":
        row["message"] = diagnose(data).message()
    return row


JOBS = {
    "scaling": (
        scaling,
        [(s, m, k) for s in ((3, 3), (4, 3), (4, 4), (5, 4)) for m in (2, 3, 4) for k in range(3)],
    ),
    "fleet": (
        fleet,
        [(m, q) for m in range(1, 7) for q in (1500, 1800, 2200, 2600, 3000, 3600, 4400, 9000)],
    ),
    "amount": (amount, range(50, 121, 5)),
    "days": (day, range(100)),
    "trouble": (trouble, tuple(TROUBLES)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    for name in sys.argv[1:] or list(JOBS):
        work, items = JOBS[name]
        if name == "scaling":
            # 時間は、この検証の中では重ならないように、一つずつ測る。
            rows = [work(item) for item in items]
        else:
            with ProcessPoolExecutor(WORKERS) as pool:
                rows = list(pool.map(work, items))
        path = ROOT / f"output/evaluation_{name}.csv"
        pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    record = {
        "seed": SEED,
        "workers": WORKERS,
        "relax": RELAX,
        "note": "測定中に、同じ計算機で別の計算が動いていた可能性がある",
        "python": sys.version.split()[0],
        "gurobi": ".".join(map(str, gurobipy.gurobi.version())),
        "networkx": nx.__version__,
        "platform": platform.platform(),
        "processor": platform.processor(),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
