"""上限の時間・荷主の数・便の数を変えて、空走行・計算時間・実行不能を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import networkx as nx
import pandas as pd

from .build_data import distance
from .diagnose import RELAX, diagnose
from .solver import ROOT, Data, Load, audit, by_hand, flow, read_data, solve

SEED = 20261229
WORKERS = 4
MANY = 999  # 台数の上限を効かせないときの値


def measure(data, limit_s=15):
    """一つの条件を解き、必要なら原因を調べ、検算、流れの下界、今のやり方の結果を並べる。"""
    started = time.perf_counter()
    found = solve(data, limit_s=limit_s)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {
        "loads": sum(v.count for v in data.loads),
        "loaded_km": sum(v.count * data.km[v.a][v.b] for v in data.loads),
        "status": found.status,
        "empty_km": found.empty,
        "bound_km": found.bound,
        "trucks": found.trucks,
        "pool": found.pool,
        "used": found.used,
        "seconds": found.seconds,
        "response_seconds": time.perf_counter() - started,
        "flow_km": flow(data)[0],
    }
    if found.loops:
        empty, trucks, problems = audit(data, found)
        row["audit_ok"] = not problems and (empty, trucks) == (found.empty, found.trucks)
    if report:
        row |= {f"need_{k}": v for k, v in report.needs.items()}
        row["causes"] = " / ".join(report.causes)
    row["hand_km"], row["hand_trucks"] = by_hand(data)
    return row


def hours(minutes):
    """運転時間の上限を変える。拘束時間の上限は、いつもその4時間上とする。"""
    data = replace(read_data(), trucks=MANY, drive_limit=minutes, duty_limit=minutes + 240)
    return {"drive_limit": minutes} | measure(data)


def partners(item):
    """14社のうち、組み合わせに加わる荷主の数を変える。"""
    count, sample = item
    base = read_data()
    chosen = random.Random(f"{SEED}-{count}-{sample}").sample(range(len(base.loads)), count)
    data = replace(base, trucks=MANY, loads=tuple(base.loads[k] for k in sorted(chosen)))
    return {"partners": count, "sample": sample} | measure(data)


def day(number):
    """便の数が、荷主ごとに0から基本の2倍の間で変わる1日を解く。"""
    rng, base = random.Random(SEED + number), read_data()
    loads = tuple(replace(v, count=rng.randint(0, 2 * v.count)) for v in base.loads)
    return {"scenario": number} | measure(replace(base, loads=loads))


def fleet(trucks):
    """台数だけを変えて、自分たちで運べない便の最小の数を求める。"""
    data = replace(read_data(), trucks=trucks)
    found = solve(data, "outside")
    empty, _, problems = audit(data, found)
    return {
        "limit": trucks,
        "status": found.status,
        "outside": sum(found.outside.values()),
        "empty_km": empty,
        "trucks": found.trucks,
        "audit_ok": not problems,
    }


def region(rng, kinds, drive_limit):
    """東西240km、南北140kmの地域に12地点を置き、kinds 種類の便を乱数で作る。"""
    spots = [(rng.uniform(0, 240), rng.uniform(0, 140)) for _ in range(12)]
    places = tuple((f"地点{i + 1}", *p) for i, p in enumerate(spots))
    km = tuple(tuple(distance(a, b) if a != b else 0 for b in spots) for a in spots)
    pairs = [(i, j) for i in range(12) for j in range(12) if 0 < km[i][j] <= 210]
    loads = tuple(
        Load(f"荷主{k + 1}", a, b, rng.randint(1, 3))
        for k, (a, b) in enumerate(rng.sample(pairs, kinds))
    )
    return Data(places, km, loads, MANY, 60, 90, drive_limit, drive_limit + 240)


def scaling(item):
    """便の種類と、1日の上限を変えて、書き出す輪の数と時間を測る。"""
    kinds, limit, sample = item
    data = region(random.Random(f"{SEED}-{kinds}-{sample}"), kinds, limit)
    return {"kinds": kinds, "drive_limit": limit, "sample": sample} | measure(data, limit_s=8)


def changed(data, shipper, **values):
    """荷主の名前で指定した便の値を変える。"""
    loads = tuple(replace(v, **values) if v.shipper == shipper else v for v in data.loads)
    return replace(data, loads=loads)


TROUBLES = {
    "車が9台しかない": lambda d: replace(d, trucks=9),
    "部品Aが3便から6便に増える": lambda d: changed(d, "部品A", count=6),
    "運転の上限が8時間、拘束が11時間になる": lambda d: replace(d, drive_limit=480, duty_limit=660),
    "積み降ろしに1便180分かかる": lambda d: replace(d, handling=180),
    "運転の上限が6時間になる": lambda d: replace(d, drive_limit=360),
}


def trouble(name):
    """運びきれなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    row = {"case": name} | measure(data)
    if row["status"] == "実行不能":
        row["message"] = diagnose(data).message()
    return row


JOBS = {
    "scaling": (
        scaling,
        [(n, h, k) for h in (540, 660) for n in (10, 20, 30, 40) for k in range(3)],
    ),
    "hours": (hours, range(360, 901, 30)),
    "partners": (partners, [(n, k) for n in range(1, 15) for k in range(100)]),
    "days": (day, range(200)),
    "fleet": (fleet, range(17)),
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
                rows = list(pool.map(work, items, chunksize=4))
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
