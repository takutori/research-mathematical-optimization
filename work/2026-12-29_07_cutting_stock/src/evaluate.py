"""条件を変えて、本数・下界との差・在庫不足・計算時間を検証する。"""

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
    ROOT,
    Data,
    Order,
    audit,
    first_fit,
    read_data,
    solve,
    solve_all_patterns,
)

SEED = 20261229
WORKERS = 6


def scale(data, rate):
    """どの注文も、本数を rate 倍にする。1本未満にはしない。"""
    orders = tuple(replace(o, count=max(round(o.count * rate), 1)) for o in data.orders)
    return replace(data, orders=orders)


CHANGES = {
    "定尺の長さ": lambda d, v: replace(d, stock=v),
    "切りしろ": lambda d, v: replace(d, kerf=v),
    "1本から取れる本数": lambda d, v: replace(d, max_pieces=v),
    "注文の本数": lambda d, v: scale(d, v / 100),
}
LEVELS = {
    "定尺の長さ": range(4000, 12001, 500),
    "切りしろ": (0, 2, 5, 10, 20, 30, 50),
    "1本から取れる本数": (2, 3, 4, 5, 6, 8, 10),
    "注文の本数": (10, 25, 50, 75, 100, 150, 200, 400),
}


def outcome(data):
    """解いた結果に、検算と今のやり方を並べる。"""
    found = solve(data)
    demand = sum(o.length * o.count for o in data.orders)
    return {
        "bars": found.bars,
        "bound": found.bound,
        "relaxed": found.relaxed,
        "hand": len(first_fit(data)),
        "metres": found.bars * data.stock / 1000,
        "waste_percent": 100 * (1 - demand / (found.bars * data.stock)),
        "kinds": len(found.plan),
        "rounds": len(found.history),
        "patterns": len(found.patterns),
        "seconds": found.seconds,
        "audit_ok": not audit(data, found.plan, found.bars),
    }


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    return {"factor": factor, "level": level} | outcome(CHANGES[factor](read_data(), level))


def random_orders(rng, kinds, low, high, most, stock=10000, max_pieces=6):
    """長さが10mm刻みで重ならない注文を、乱数で作る。"""
    lengths = rng.sample(range(low, high + 1, 10), kinds)
    orders = tuple(Order(f"注文{k + 1}", w, rng.randint(1, most)) for k, w in enumerate(lengths))
    return Data(orders, stock, 5, max_pieces, 10**6)


def condition(number):
    """乱数で作った注文を解き、下界と差があれば、全部の切り方で本当の最適値を調べる。"""
    rng = random.Random(SEED + number)
    most = rng.choice((3, 10, 50))
    data = random_orders(rng, rng.randint(6, 12), 1500, 6000, most)
    started = time.perf_counter()
    row = {"scenario": number, "kinds_ordered": len(data.orders), "most": most} | outcome(data)
    row["response_seconds"] = time.perf_counter() - started
    if row["bars"] > row["bound"]:
        exact = solve_all_patterns(data)
        if exact:
            row |= {"exact": exact[0], "exact_proved": exact[1]}
    return row


TROUBLES = {
    "在庫が76本（ちょうど）": lambda d: replace(d, available=76),
    "在庫が75本": lambda d: replace(d, available=75),
    "在庫が70本": lambda d: replace(d, available=70),
    "1本から3本までしか取れない": lambda d: replace(d, max_pieces=3),
    "注文が1.2倍になる": lambda d: scale(d, 1.2),
    "定尺が3.5mしかない": lambda d: replace(d, stock=3500),
}


def trouble(name):
    """在庫が足りなくなりそうな条件を診断する。"""
    report = diagnose(TROUBLES[name](read_data()))
    row = {"case": name, "status": report.status, "causes": " / ".join(report.causes)}
    for key, pair in (("buy", report.buy), ("defer", report.defer)):
        if pair:
            row |= {f"{key}_low": pair[0], f"{key}_high": pair[1]}
    row["left"] = " ".join(f"{name}{n}本" for name, n in report.left)
    return row


def count_patterns(data):
    """空でない切り方の数を、書き出さずに数える（動的最適化）。"""
    room = data.stock + data.kerf
    ways = {(0, 0): 1}
    for o in data.orders:
        step, after = o.length + data.kerf, {}
        for (length, pieces), n in ways.items():
            for t in range(o.count + 1):
                key = (length + t * step, pieces + t)
                if key[0] > room or key[1] > data.max_pieces:
                    break
                after[key] = after.get(key, 0) + n
        ways = after
    return sum(ways.values()) - 1


def scaling(item):
    """注文の種類の数と、本数の多さを、別々に変えて時間を測る。"""
    factor, level, sample = item
    rng = random.Random(SEED + 1000 * level + sample)
    kinds = level if factor == "種類" else 10
    data = random_orders(rng, kinds, 1500, 6000, 50)
    if factor == "本数":
        data = scale(random_orders(random.Random(SEED + sample), kinds, 1500, 6000, 50), level)
    row = {"factor": factor, "level": level, "sample": sample}
    row["pieces"] = sum(o.count for o in data.orders)
    row["all_patterns"] = count_patterns(data)
    return row | outcome(data)


JOBS = {
    "scaling": (
        scaling,
        [("種類", n, k) for n in (5, 10, 20, 30, 40, 60) for k in range(3)]
        + [("本数", n, k) for n in (1, 10, 100) for k in range(3)],
    ),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(200)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    for name in sys.argv[1:] or list(JOBS):
        work, items = JOBS[name]
        if name == "scaling":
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
