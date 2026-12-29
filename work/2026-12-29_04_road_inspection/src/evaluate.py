"""条件を変えて、余分な走行・計算時間・実行不能を検証する。"""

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

from .diagnose import diagnose
from .solver import (
    RELAX,
    ROOT,
    Data,
    Road,
    all_roads,
    audit,
    by_hand,
    islands,
    postman,
    read_data,
    route,
    solve,
)

SEED = 20261229
WORKERS = 6
FREE = 1e6  # 時間の上限を効かせないときの値（分）


def choose(data, chosen):
    """点検する道を、番号の集まり chosen だけにする。"""
    roads = tuple(replace(r, inspect=e in chosen) for e, r in enumerate(data.roads))
    return replace(data, roads=roads)


def grow(rng, data, count):
    """事務所から、つながった形のまま広げて count 本の道を選ぶ。"""
    touched, chosen = {data.office}, set()
    while len(chosen) < count:
        near = [
            e
            for e, r in enumerate(data.roads)
            if e not in chosen and (r.a in touched or r.b in touched)
        ]
        e = rng.choice(near)
        chosen.add(e)
        touched |= {data.roads[e].a, data.roads[e].b}
    return chosen


def measure(data, limit_s=30):
    """一つの条件を解き、検算と今のやり方の結果を並べる。"""
    started = time.perf_counter()
    found = solve(data, limit_s=limit_s)
    legs = route(data, found.inspected, found.extra)
    extra, _, problems = audit(data, legs)
    seconds = time.perf_counter() - started
    need = [e for e, r in enumerate(data.roads) if r.inspect]
    hand, _, hand_problems = audit(data, by_hand(data))
    match = postman(data)
    return {
        "status": found.status,
        "inspect_m": sum(data.roads[e].meters for e in need),
        "extra_m": found.extra_m,
        "bound_m": found.bound,
        "hand_m": hand,
        "matching_m": None
        if match is None
        else sum(data.roads[e].meters * k for e, k in match.items()),
        "islands": len(islands(data, need)),
        "cuts": found.cuts,
        "seconds": found.seconds,
        "response_seconds": seconds,
        "audit_ok": not problems and not hand_problems and extra == found.extra_m,
    }


def ratio(item):
    """点検する道の割合と選び方を変えて解く。"""
    percent, way, sample = item
    data = replace(read_data(), limit=FREE)
    rng = random.Random(f"{SEED}-{percent}-{sample}")
    count = round(len(data.roads) * percent / 100)
    chosen = (
        grow(rng, data, count)
        if way == "つながっている"
        else set(rng.sample(range(len(data.roads)), count))
    )
    row = {"percent": percent, "way": way, "sample": sample}
    return row | measure(choose(data, chosen))


def city(rng, side):
    """side×side の格子をくずした道路網を作る。1割の道を、つながりを保って除く。"""
    spots = [
        (x + rng.uniform(-0.25, 0.25), y + rng.uniform(-0.25, 0.25))
        for y in range(side)
        for x in range(side)
    ]
    ends = [(i, i + 1) for i in range(side * side) if (i + 1) % side]
    ends += [(i, i + side) for i in range(side * (side - 1))]
    graph = nx.Graph(ends)
    for a, b in rng.sample(ends, len(ends) // 10):
        graph.remove_edge(a, b)
        if not nx.has_path(graph, a, b):
            graph.add_edge(a, b)
    roads = tuple(
        Road(a, b, round(1000 * math.dist(spots[a], spots[b])), False)
        for a, b in sorted(graph.edges)
    )
    places = tuple((f"地点{i + 1}", *p) for i, p in enumerate(spots))
    office = side * side // 2 + side // 2
    return Data(places, roads, office, 30, 15, FREE)


def scaling(item):
    """道路網の大きさと、点検する道の割合を変えて、時間を測る。"""
    side, percent, sample = item
    rng = random.Random(f"{SEED}-{side}-{percent}-{sample}")
    base = city(rng, side)
    count = round(len(base.roads) * percent / 100)
    data = choose(base, set(rng.sample(range(len(base.roads)), count)))
    row = {"places": side * side, "roads": len(base.roads), "percent": percent, "sample": sample}
    return row | measure(data, limit_s=10)


def limits(minutes):
    """毎日の重点点検で、時間の上限だけを変えて、点検できる本数を調べる。"""
    data = replace(read_data(), limit=minutes)
    found = solve(data)
    row = {"limit": minutes, "status": found.status}
    if found.status == "実行不能":
        found = solve(data, relax="別の日に回す")
    legs = route(data, found.inspected, found.extra)
    kept = choose(data, set(found.inspected))
    return row | {
        "inspected": len(found.inspected),
        "extra_m": found.extra_m,
        "minutes": found.minutes,
        "seconds": found.seconds,
        "audit_ok": not audit(kept, legs)[2],
    }


def closure(number):
    """点検しない道が、1本ごとに15%の確率で通行止めになった日を解き、必要なら原因を調べる。"""
    rng, base = random.Random(SEED + number), read_data()
    roads = tuple(replace(r, open=r.inspect or rng.random() >= 0.15) for r in base.roads)
    data = replace(base, roads=roads)
    started = time.perf_counter()
    found = solve(data)
    row = {"scenario": number, "closed": sum(not r.open for r in roads), "status": found.status}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {
            f"need_{k}": v.amount if v.status == "最適" else v.status
            for k, v in report.needs.items()
        }
        row["causes"] = " / ".join(report.causes)
    else:
        row |= {"extra_m": found.extra_m, "minutes": found.minutes}
        row["audit_ok"] = not audit(data, route(data, found.inspected, found.extra))[2]
    row["response_seconds"] = time.perf_counter() - started
    return row


def close(data, names):
    """名前で指定した道を通行止めにする。"""
    roads = tuple(
        replace(r, open=r.open and data.name(e) not in names) for e, r in enumerate(data.roads)
    )
    return replace(data, roads=roads)


TROUBLES = {
    "上限が100分になる": lambda d: replace(d, limit=100),
    "病院-東橋が通行止め": lambda d: close(d, ("病院-東橋",)),
    "南へ渡る道が4本とも通行止め": lambda d: close(
        d, ("西の森-西橋", "市役所-中橋", "病院-東橋", "病院-水門")
    ),
    "全線点検を300分で終える": lambda d: all_roads(d, 300),
    "全線点検を250分で終える": lambda d: all_roads(d, 250),
}


def trouble(name):
    """点検しきれなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    found = solve(data)
    row = {"case": name, "status": found.status, "minutes": found.minutes}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {
            f"need_{k}": v.amount if v.status == "最適" else v.status
            for k, v in report.needs.items()
        }
        row["message"] = report.message()
    return row


PERCENTS = (10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
JOBS = {
    "scaling": (
        scaling,
        [(s, p, k) for s in (5, 8, 11, 14, 17, 19) for p in (20, 50, 100) for k in range(3)],
    ),
    "ratio": (
        ratio,
        [(p, w, k) for p in PERCENTS for w in ("ばらばら", "つながっている") for k in range(100)],
    ),
    "limits": (limits, range(0, 131, 10)),
    "closures": (closure, range(200)),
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
