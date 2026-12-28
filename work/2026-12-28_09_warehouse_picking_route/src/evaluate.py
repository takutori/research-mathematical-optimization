"""条件を変えて、結果・急な通行止め・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .build_data import SETTINGS, random_picks
from .diagnose import diagnose
from .solver import ROOT, Data, audit, read_data, s_shape, solve, unreachable

SEED = 20261228
WORKERS = 6


def order_of(seed, count, heavy=0.25, blocked=(), **settings):
    """乱数で作った注文を、基本条件の倉庫で集める入力を返す。"""
    picks = random_picks(random.Random(seed), count, heavy)
    return Data(picks=picks, blocked=tuple(blocked), **(SETTINGS | settings))


def block(rng, count):
    """通れない所を、乱数で count か所選ぶ。"""
    places = [(a, b) for a in range(1, 9) for b in range(11)]
    return tuple(sorted(rng.sample(places, count)))


def compare(data, found):
    """求めた結果を、1歩ずつ歩く検算と、今のやり方に並べる。"""
    row = {"status": found.status, "value": found.value, "cuts": found.cuts}
    if found.order:
        length, _, problems = audit(data, found.order)
        row["audit_ok"] = not problems and abs(length - found.value) < 1e-6
    now = s_shape(data)
    return row | {"s_value": audit(data, now)[0] if now else None}


SWEEP = {
    "品数": ((5, 10, 15, 20, 30, 40, 50), lambda s, v: order_of(s, v)),
    "重い品の割合": ((0, 10, 25, 50, 75, 100), lambda s, v: order_of(s, 24, v / 100)),
    "真ん中の横の通路": ((0, 3, 5, 7), lambda s, v: order_of(s, 24, middle=v)),
    "重い品を先にする": ((0, 1), lambda s, v: order_of(s, 24, heavy_first=bool(v))),
    "通れない所の数": (
        (0, 1, 2, 4, 6, 8),
        lambda s, v: order_of(s, 24, blocked=block(random.Random(s + 500), v)),
    ),
}


def sweep(item):
    """一つの条件だけを変えて、20通りの注文を解く。"""
    factor, level, sample = item
    data = SWEEP[factor][1](SEED + sample, level)
    return {"factor": factor, "level": level, "sample": sample} | compare(data, solve(data))


def condition(number):
    """乱数で変えた一つの条件を解き、必要なら原因を調べる。"""
    rng = random.Random(SEED + 1000 + number)
    data = order_of(
        rng.random(), rng.randint(15, 40), rng.uniform(0, 0.5), block(rng, rng.randint(0, 6))
    )
    started = time.perf_counter()
    found = solve(data)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "stops": len(data.stops) - 1, "blocked": len(data.blocked)}
    row |= {"response_seconds": time.perf_counter() - started} | compare(data, found)
    if report:
        row |= {"lost": len(report.items), "opened": len(report.opened)}
        row |= {"after": report.after.value, "later": report.later and report.later.value}
    return row


def closure(sample):
    """集め始める前に、通るはずの1か所が急に通れなくなったときの、距離の増え方を調べる。"""
    data, rng = read_data(), random.Random(SEED + sample)
    plans = {"提案": solve(data).order, "今のやり方": s_shape(data)}
    path = audit(data, plans["提案"])[1]
    used = sorted({(s[1], s[2]) for s in path if s[0] == "棚"} - set(data.blocked))
    changed = replace(data, blocked=(*data.blocked, rng.choice(used)))
    row = {"sample": sample, "blocked": str(changed.blocked[-1]), "before": solve(data).value}
    if unreachable(changed):
        return row | {"status": "行けない品がある"}
    row |= {"status": "最適", "again": solve(changed).value}
    return row | {name: audit(changed, order)[0] for name, order in plans.items()}


TROUBLES = {
    "通路1の棚8の両側がふさがる": lambda: replace(
        read_data(), blocked=((1, 7), (1, 8), *read_data().blocked)
    ),
    "通路7の奥が、途中と奥でふさがる": lambda: replace(
        read_data(), blocked=((7, 8), (7, 10), *read_data().blocked)
    ),
    "通路2と通路8の手前側がふさがる": lambda: replace(
        read_data(), blocked=((2, 0), (2, 5), (8, 0), (8, 5))
    ),
}


def trouble(name):
    """行けない品が出る条件を診断する。"""
    data = TROUBLES[name]()
    found = solve(data)
    row = {"case": name, "status": found.status, "value": found.value}
    if found.status == "実行不能":
        row["message"] = diagnose(data).message()
    return row


def scaling(item):
    """立ち寄る点の数を変えて、求解時間、足した式の数、最初の下界を測る。"""
    count, sample = item
    data = order_of(SEED + 1000 * count + sample, count)
    found, loose = solve(data), solve(data, continuous=True)
    row = {"stops": count, "sample": sample, "status": found.status, "value": found.value}
    row |= {"bound": found.bound, "cuts": found.cuts, "seconds": found.seconds}
    return row | {"first_bound": loose.bound}


JOBS = {
    "scaling": (scaling, [(n, k) for n in (10, 20, 30, 40, 50, 60) for k in range(3)]),
    "sweep": (sweep, [(f, v, k) for f, (vs, _) in SWEEP.items() for v in vs for k in range(20)]),
    "closure": (closure, range(100)),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(100)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    for name in sys.argv[1:] or JOBS:
        work, items = JOBS[name]
        if name in ("scaling", "trouble"):
            # 時間は、他の計算と重ならないように、一つずつ測る。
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
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
