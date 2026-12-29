"""条件を変えて、結果・便の遅れ・実行不能・計算時間を検証する。"""

import json
import math
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import combinations, product

import gurobipy
import pandas as pd

from .diagnose import diagnose
from .solver import (
    RELAX,
    ROOT,
    Trip,
    apart,
    audit,
    by_hand,
    is_order,
    most_at_once,
    read_data,
    solve,
)

SEED = 20261229
WORKERS = 6
LIMIT_S = 20


def slower(data, rate):
    """空車の移動時間を rate 倍し、分に切り上げる。"""
    travel = tuple(tuple(math.ceil(round(v * rate, 9)) for v in row) for row in data.travel)
    return replace(data, travel=travel)


def one_kind(data):
    """どの便も大型で走れるように、便の数だけ大型を置く。車種の区別がなくなる。"""
    return replace(data, fleet=(len(data.trips), 0))


CHANGES = {
    "準備の時間（分）": lambda d, v: replace(d, ready=v),
    "空車の移動時間の倍率": slower,
    "大型の台数": lambda d, v: replace(d, fleet=(v, d.fleet[1])),
}
LEVELS = {
    "準備の時間（分）": (0, 5, 10, 15, 20, 30, 45, 60),
    "空車の移動時間の倍率": (0.5, 0.8, 1.0, 1.2, 1.5, 2.0),
    "大型の台数": (3, 4, 5, 6),
}


def compare(data, found):
    """求めた結果を、モデルを使わない検算と、今のやり方に並べる。"""
    row = {"status": found.status, "empty": found.empty, "seconds": found.seconds}
    row |= {"apart": len(apart(data)), "at_once": most_at_once(data)}
    if found.buses:
        empty, problems = audit(data, found.buses, found.refused)
        row |= {"buses": len(found.buses), "bus_bound": found.bus_bound}
        row |= {"empty_bound": found.empty_bound}
        row["audit_ok"] = not problems and empty == found.empty
    if hand := by_hand(data):
        row |= {"hand_buses": len(hand), "hand_empty": audit(data, hand)[0]}
    return row


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    data = CHANGES[factor](read_data(), level)
    return {"factor": factor, "level": level} | compare(data, solve(data, limit_s=LIMIT_S))


def more_buses(extra):
    """最小の台数より多く使ってよいとき、空車の移動がどれだけ減るか。"""
    found = solve(read_data(), extra=extra, limit_s=LIMIT_S)
    return {"extra": extra, "buses": len(found.buses), "empty": found.empty}


def move(data, moves):
    """便の番号から分への対応 moves のとおりに、便の時刻を動かす。"""
    trips = tuple(
        replace(t, start=t.start + moves.get(i, 0), end=t.end + moves.get(i, 0))
        for i, t in enumerate(data.trips)
    )
    return replace(data, trips=trips)


def shift(item):
    """1本の便だけを、前か後ろに動かして解く。"""
    number, minutes = item
    data = read_data()
    found = solve(move(data, {number: minutes}), limit_s=LIMIT_S)
    row = {"trip": data.trips[number].name, "minutes": minutes, "in_proof": number in apart(data)}
    return row | {"status": found.status, "buses": len(found.buses), "empty": found.empty}


def shift_two(item):
    """2本の便を、それぞれ30分だけ前か後ろに動かして解く。"""
    (i, first), (j, second) = item
    data = read_data()
    found = solve(move(data, {i: first, j: second}), limit_s=LIMIT_S)
    row = {"trip_1": data.trips[i].name, "minutes_1": first}
    row |= {"trip_2": data.trips[j].name, "minutes_2": second}
    return row | {"status": found.status, "buses": len(found.buses), "empty": found.empty}


def random_day(rng, count, fleet=None):
    """基本条件と同じ場所の間で、便を乱数で作る。

    Parameters
    ----------
    rng : random.Random
        乱数。
    count : int
        便の数。
    fleet : tuple of int, optional
        大型と中型の台数。なければ、どちらも便の数と同じにする。
    """
    base, trips = read_data(), []
    for k in range(count):
        origin, dest = rng.sample(range(1, len(base.places)), 2)
        start = 420 + 10 * rng.randrange(72)
        length = base.travel[origin][dest] + rng.randint(5, 40)
        trips.append(Trip(f"便{k + 1}", origin, dest, start, start + length, rng.random() < 0.5))
    trips.sort(key=lambda t: (t.start, t.name))
    return replace(base, trips=tuple(trips), fleet=fleet or (count, count))


def condition(number):
    """乱数で作った1日を解き、必要なら原因を調べる。車種を区別しない場合も解く。"""
    rng = random.Random(SEED + number)
    data = random_day(rng, rng.randint(18, 26), (rng.randint(3, 6), rng.randint(2, 5)))
    started = time.perf_counter()
    found = solve(data, limit_s=LIMIT_S)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "response_seconds": time.perf_counter() - started}
    row |= {"trips": len(data.trips), "large": data.fleet[0], "medium": data.fleet[1]}
    row |= compare(data, found) | {"one_kind_buses": len(solve(one_kind(data)).buses)}
    row["is_order"] = is_order(data)
    if report:
        row |= {f"need_{k}": "不可" if v is None else v for k, v in report.needs.items()}
        row["causes"] = " ".join(report.causes)
    return row


def late_rate(data, buses, most, count=2000):
    """便の終わりが、0分から most 分まで独立に遅れるとき、次の便の出発が1本でも遅れる割合。

    出発が遅れた便は、その分だけ終わりも遅れる。準備と空車の移動の時間は変えない。
    """
    rng, late = random.Random(SEED), 0
    for _ in range(count):
        delay = [rng.uniform(0, most) for _ in data.trips]
        wrong = False
        for bus in buses:
            free, here = -math.inf, 0
            for i in bus.trips:
                t = data.trips[i]
                begin = max(t.start, free + data.travel[here][t.origin])
                wrong = wrong or begin > t.start
                free, here = begin + t.end - t.start + delay[i] + data.ready, t.dest
        late += wrong
    return late / count


def delay(most):
    """準備の時間を長めに見積もった計画と、今のやり方の、遅れにくさを比べる。"""
    data, row = read_data(), {"most": most}
    plans = {"提案": solve(data).buses, "今のやり方": by_hand(data)}
    plans["余裕10分の計画"] = solve(replace(data, ready=data.ready + 10)).buses
    for name, buses in plans.items():
        row[f"late_{name}"] = late_rate(data, buses, most)
        row |= {f"buses_{name}": len(buses), f"empty_{name}": audit(data, buses)[0]}
    return row


TROUBLES = {
    "大型が3台しかない": lambda d: replace(d, fleet=(3, d.fleet[1])),
    "大型4台だけで、中型がない": lambda d: replace(d, fleet=(4, 0)),
    "大型が4台、中型が1台で、準備に45分かける": lambda d: replace(d, fleet=(4, 1), ready=45),
}


def trouble(name):
    """走らせられなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    found = solve(data, limit_s=LIMIT_S)
    row = {"case": name, "status": found.status, "empty": found.empty}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {f"need_{k}": "不可" if v is None else v for k, v in report.needs.items()}
        row["message"] = report.message()
    return row


def scaling(item):
    """便の数を変えて、求解時間を測る。"""
    count, sample = item
    data = random_day(random.Random(SEED + 1000 * count + sample), count)
    row = {"trips": count, "sample": sample}
    started = time.perf_counter()
    try:
        found = solve(data, limit_s=LIMIT_S)
    except ValueError:
        return row | {"status": "上限超え"}
    total = time.perf_counter() - started
    row |= {"status": found.status, "variables": found.variables, "buses": len(found.buses)}
    return row | {"seconds": found.seconds, "total_seconds": total}


JOBS = {
    "scaling": (scaling, [(n, k) for n in (10, 20, 30, 40, 50, 60) for k in range(3)]),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "more": (more_buses, (0, 1, 2, 3)),
    "shift": (shift, [(i, v) for i in range(23) for v in (-30, -20, -10, 10, 20, 30)]),
    "shift_two": (
        shift_two,
        [
            ((i, a), (j, b))
            for i, j in combinations(range(23), 2)
            for a, b in product((-30, 30), repeat=2)
        ],
    ),
    "delay": (delay, (5, 10, 20, 30)),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(100)),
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
