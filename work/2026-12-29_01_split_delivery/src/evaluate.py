"""条件を変えて、結果・当日の増量・実行不能・計算時間を検証する。"""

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

from .build_data import travel_table
from .diagnose import diagnose
from .solver import (
    RELAX,
    ROOT,
    Customer,
    audit,
    by_hand,
    least_trucks,
    read_data,
    solve,
    visits_of,
)

SEED = 20261229
WORKERS = 6
LIMIT_S = 20


def each(data, change):
    """届け先を一つずつ change で作り直す。"""
    return replace(data, customers=tuple(change(c) for c in data.customers))


def spare_visits(data, more):
    """荷受けの回数の上限を、注文を運ぶのに最低限要る回数に、more 回を足した数にする。"""
    cap = data.capacity
    return each(data, lambda c: replace(c, max_visits=-(-c.demand // cap) + more))


CHANGES = {
    "余分に分けてよい回数": spare_visits,
    "荷受けの費用": lambda d, v: replace(d, visit_yen=v),
    "1回の最低枚数": lambda d, v: replace(d, min_drop=v),
    "積載量": lambda d, v: replace(d, capacity=v),
    "トラックの台数": lambda d, v: replace(d, trucks=v),
    "1台が回る件数": lambda d, v: replace(d, max_stops=v),
}
LEVELS = {
    "余分に分けてよい回数": (0, 1, 2),
    "荷受けの費用": (0, 1500, 5000, 10000, 15000, 20000, 25000),
    "1回の最低枚数": (1, 2, 3, 4),
    "積載量": (8, 9, 10, 11, 12, 13, 14),
    "トラックの台数": (8, 9, 10, 11),
    "1台が回る件数": (1, 2, 3),
}


def compare(data, found):
    """求めた結果を、モデルを使わない検算と、今のやり方に並べる。"""
    row = {"status": found.status, "cost": found.cost, "gap": found.gap}
    row |= {"bound": found.bound, "seconds": found.seconds}
    if found.trucks:
        cost, problems = audit(data, found.trucks, found.left)
        row |= {"trucks": len(found.trucks), "visits": sum(visits_of(found.trucks).values())}
        row["audit_ok"] = not problems and cost == found.cost
    hand = by_hand(data, LIMIT_S)
    if hand:
        row |= {"hand_cost": audit(data, hand)[0], "hand_trucks": len(hand)}
        row["hand_visits"] = sum(visits_of(hand).values())
    return row


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    data = CHANGES[factor](read_data(), level)
    return {"factor": factor, "level": level} | compare(data, solve(data, limit_s=LIMIT_S))


SIZES = {
    "2〜4枚": (2, 4),
    "5枚": (5, 5),
    "6〜7枚": (6, 7),
    "8〜9枚": (8, 9),
    "11〜19枚": (11, 19),
}


def random_day(rng, demands, slack=None):
    """基本条件と同じ広さの町で、届け先の位置を乱数で作る。

    Parameters
    ----------
    rng : random.Random
        乱数。
    demands : sequence of int
        届け先ごとの枚数。
    slack : int, optional
        枚数の合計だけから決まる最小の台数に足す、余裕の台数。なければ届け先の数の2倍にする。
    """
    base = read_data()
    customers = tuple(
        Customer(
            f"届け先{k + 1}",
            round(rng.uniform(1, 28), 1),
            round(rng.uniform(1, 21), 1),
            n,
            -(-n // base.capacity) + 1,
        )
        for k, n in enumerate(demands)
    )
    travel = travel_table([base.depot, *((c.x, c.y) for c in customers)])
    data = replace(base, customers=customers, travel=travel, trucks=2 * len(customers))
    return data if slack is None else replace(data, trucks=least_trucks(data) + slack)


def by_size(item):
    """注文の大きさをそろえて、分けることの効果を測る。"""
    name, sample = item
    rng = random.Random(f"{SEED}-{name}-{sample}")
    data = random_day(rng, [rng.randint(*SIZES[name]) for _ in range(9)])
    return {"size": name, "sample": sample} | compare(data, solve(data, limit_s=LIMIT_S))


def mixed_demands(rng, count):
    """小口、半分強、大口が混ざった注文の枚数を作る。"""
    kinds = ((2, 5), (6, 7), (6, 7), (8, 9), (11, 19))
    return [rng.randint(*rng.choice(kinds)) for _ in range(count)]


def condition(number):
    """乱数で作った1日を解き、必要なら原因を調べる。"""
    rng = random.Random(SEED + number)
    data = random_day(rng, mixed_demands(rng, 10), rng.choice((-1, 0, 0, 1, 2)))
    refuse = rng.random() < 0.3
    data = spare_visits(data, 0) if refuse else data
    started = time.perf_counter()
    found = solve(data, limit_s=LIMIT_S)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "response_seconds": time.perf_counter() - started}
    row |= {"refuse_split": refuse, "spare_trucks": data.trucks - least_trucks(data)}
    row |= compare(data, found)
    if report:
        row |= {f"need_{k}": "不可" if v is None else v for k, v in report.needs.items()}
        row["causes"] = " ".join(report.causes)
    return row


def fits(data, trucks, demands):
    """各トラックの行き先を変えずに、枚数だけを積み替えて、demands を運べるかを調べる。

    トラックから届け先へ流す、最大流の問題として解く。
    """
    graph = nx.DiGraph()
    for k, t in enumerate(trucks):
        graph.add_edge("出発", ("車", k), capacity=data.capacity)
        for i in t.route.order:
            graph.add_edge(("車", k), ("届け先", i))
    for i, n in zip(data.ids, demands, strict=True):
        graph.add_edge(("届け先", i), "到着", capacity=n)
    return nx.maximum_flow_value(graph, "出発", "到着") == sum(demands)


def surprise(percent):
    """当日の朝、届け先ごとに percent % の確率で1枚増えたとき、同じ行き先のまま運べる割合。"""
    data, rng, count = read_data(), random.Random(SEED), 1000
    plans = {"提案": solve(data).trucks, "今のやり方": by_hand(data)}
    plans["1枚ずつ空けた計画"] = solve(replace(data, capacity=data.capacity - 1)).trucks
    ok = dict.fromkeys(plans, 0)
    for _ in range(count):
        demands = [c.demand + (rng.random() < percent / 100) for c in data.customers]
        for name, trucks in plans.items():
            ok[name] += fits(data, trucks, demands)
    return {"percent": percent} | {f"ok_{k}": v / count for k, v in ok.items()}


TROUBLES = {
    "トラックが8台しかない": lambda d: replace(d, trucks=8),
    "どの届け先も、荷受けは1回だけと言う": lambda d: each(d, lambda c: replace(c, max_visits=1)),
    "トラックが9台で、余分に分けるのを断られる": lambda d: spare_visits(replace(d, trucks=9), 0),
    "1回に4枚以上を降ろすことにする": lambda d: replace(d, min_drop=4),
}


def trouble(name):
    """運べなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    found = solve(data, limit_s=LIMIT_S)
    row = {"case": name, "status": found.status, "cost": found.cost}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {f"need_{k}": "不可" if v is None else v for k, v in report.needs.items()}
        row["message"] = report.message()
    return row


def scaling(item):
    """届け先の数を変えて、下限の式を足すときと足さないときの、求解時間を測る。"""
    stops, count, sample = item
    rng = random.Random(SEED + 1000 * count + sample)
    data = replace(random_day(rng, mixed_demands(rng, count)), max_stops=stops)
    row = {"max_stops": stops, "customers": count, "sample": sample}
    for name, strong in (("strong", True), ("weak", False)):
        try:
            found = solve(data, strong=strong, limit_s=5)
        except ValueError:
            return row | {"strong_status": "上限超え"}
        row |= {"routes": found.candidates, f"{name}_status": found.status}
        row |= {f"{name}_seconds": found.seconds, f"{name}_gap": found.gap}
        row |= {f"{name}_rate": found.bound / found.cost if found.cost else None}
    return row


JOBS = {
    "scaling": (
        scaling,
        [
            (s, n, k)
            for s, ns in ((2, (8, 12, 16)), (3, (8, 10, 12, 13)))
            for n in ns
            for k in (0, 1)
        ],
    ),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "size": (by_size, [(n, k) for n in SIZES for k in range(5)]),
    "surprise": (surprise, (5, 10, 20, 30)),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(60)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    names = sys.argv[1:] or list(JOBS)
    for name in names:
        work, items = JOBS[name]
        if name == "scaling":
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
        "limit_s": LIMIT_S,
        "relax": RELAX,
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
