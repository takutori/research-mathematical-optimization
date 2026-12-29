"""条件を変えて、結果・時間のずれ・実行不能・計算時間を検証する。"""

import json
import math
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .diagnose import diagnose, later
from .solver import (
    RELAX,
    ROOT,
    RULES,
    Job,
    audit,
    empty_minutes,
    list_routes,
    read_data,
    route_of,
    solve,
    timeline,
)

SEED = 20261229
WORKERS = 6
LIMIT_S = 20


def slower(data, rate):
    """移動時間を rate 倍し、分に切り上げる。"""
    travel = tuple(tuple(math.ceil(round(v * rate, 9)) for v in row) for row in data.travel)
    return replace(data, travel=travel)


CHANGES = {
    "積載量": lambda d, v: replace(d, capacity=v),
    "1台が運ぶ荷物": lambda d, v: replace(d, max_jobs=v),
    "納期をずらす（分）": later,
    "移動時間の倍率": slower,
    "トラックの台数": lambda d, v: replace(d, trucks=v),
}
LEVELS = {
    "積載量": (5, 6, 7, 8, 9, 10, 12),
    "1台が運ぶ荷物": (1, 2, 3, 4, 5),
    "納期をずらす（分）": (-30, -20, -10, 0, 30, 60, 120),
    "移動時間の倍率": (0.5, 0.8, 1.0, 1.2, 1.5),
    "トラックの台数": (2, 3, 4, 5),
}


def compare(data, found):
    """求めた結果を、モデルを使わない検算と、積み合わせない案に並べる。"""
    row = {"status": found.status, "cost": found.cost, "bound": found.bound}
    row |= {"seconds": found.seconds, "routes": found.candidates}
    if found.routes:
        cost, problems = audit(data, found.routes, found.skipped)
        row |= {"trucks": len(found.routes), "empty": empty_minutes(data, found.routes)}
        row["audit_ok"] = not problems and cost == found.cost
    old = solve(data, limit_s=LIMIT_S, rule=RULES[2])
    if old.status == "最適":
        row |= {"old_cost": old.cost, "old_trucks": len(old.routes)}
        row["old_empty"] = empty_minutes(data, old.routes)
    return row


def stage(rule):
    """積み方の決まりだけを変えて解く。台数の上限は外す。"""
    data = read_data()
    data = replace(data, trucks=len(data.jobs))
    found = solve(data, limit_s=LIMIT_S, rule=rule)
    travel = sum(v.travel for v in found.routes)
    row = {"rule": rule, "status": found.status, "routes": found.candidates, "cost": found.cost}
    row |= {"trucks": len(found.routes), "travel": travel}
    return row | {"empty": empty_minutes(data, found.routes)}


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    data = CHANGES[factor](read_data(), level)
    return {"factor": factor, "level": level} | compare(data, solve(data, limit_s=LIMIT_S))


def random_day(rng, count, sizes=(2, 7), trucks=None):
    """基本条件と同じ工場の間で、荷物を乱数で作る。

    Parameters
    ----------
    rng : random.Random
        乱数。
    count : int
        荷物の数。
    sizes : tuple of int
        枚数の範囲。
    trucks : int, optional
        台数。なければ荷物の数と同じにする。
    """
    base, jobs = read_data(), []
    for k in range(count):
        origin, dest = rng.sample(range(1, len(base.places)), 2)
        ready, minutes = 450 + 10 * rng.randrange(34), rng.choice((10, 15))
        due = ready + minutes + base.travel[origin][dest] + 10 * rng.randint(1, 9)
        name = chr(ord("A") + k)
        jobs.append(Job(name, origin, dest, rng.randint(*sizes), minutes, ready, due))
    return replace(base, jobs=tuple(jobs), trucks=count if trucks is None else trucks)


SIZES = {"1〜2枚": (1, 2), "3〜4枚": (3, 4), "5〜6枚": (5, 6), "7〜8枚": (7, 8)}


def by_size(item):
    """荷物の大きさをそろえて、積み合わせる効果を測る。位置と時刻は大きさによらず同じ。"""
    name, sample = item
    data, rng = random_day(random.Random(SEED + sample), 12), random.Random(SEED - sample)
    jobs = tuple(replace(j, load=rng.randint(*SIZES[name])) for j in data.jobs)
    data = replace(data, jobs=jobs)
    return {"size": name, "sample": sample} | compare(data, solve(data, limit_s=LIMIT_S))


def condition(number):
    """乱数で作った1日を解き、必要なら原因を調べる。"""
    rng = random.Random(SEED + 100 + number)
    data = random_day(rng, rng.randint(9, 13), trucks=rng.randint(3, 6))
    started = time.perf_counter()
    found = solve(data, limit_s=LIMIT_S)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "response_seconds": time.perf_counter() - started}
    row |= {"jobs": len(data.jobs), "limit": data.trucks} | compare(data, found)
    if report:
        row |= {f"need_{k}": "不可" if v is None else v for k, v in report.needs.items()}
        row["causes"] = " ".join(report.causes)
    return row


def careful(data, rate):
    """移動と作業の時間を rate 倍に見積もって解いた計画を、元の時間で回るルートに直す。"""
    jobs = tuple(replace(j, minutes=math.ceil(round(j.minutes * rate, 9))) for j in data.jobs)
    found = solve(slower(replace(data, jobs=jobs), rate), limit_s=LIMIT_S)
    return tuple(route_of(data, v.stops) for v in found.routes)


def late_rate(data, routes, width, count=1000):
    """移動と作業の時間が、1回ごとに独立に ±width の割合でずれるとき、1つでも遅れる割合。"""
    rng = random.Random(SEED)

    def stretch():
        return rng.uniform(1 - width, 1 + width)

    late = 0
    for _ in range(count):
        # 途中で打ち切らずに全部の車を調べ、乱数の使い方を毎回同じにする。
        late += sum(len(timeline(data, v.stops, v.depart, stretch)[2]) for v in routes) > 0
    return late / count


def delay(percent):
    """時間のずれの幅を決めて、計画ごとに、納期に1つでも遅れる割合を測る。"""
    data, row = read_data(), {"percent": percent}
    plans = {
        "提案": solve(data).routes,
        "積み合わせない": solve(data, rule=RULES[2]).routes,
        "1割の余裕を見た計画": careful(data, 1.1),
    }
    for name, routes in plans.items():
        row[f"late_{name}"] = late_rate(data, routes, percent / 100)
        row[f"cost_{name}"] = audit(data, routes)[0]
    return row


def change_job(data, name, **changes):
    """名前で選んだ荷物だけを変える。"""
    return replace(
        data, jobs=tuple(replace(j, **changes) if j.name == name else j for j in data.jobs)
    )


TROUBLES = {
    "トラックが2台しかない": lambda d: replace(d, trucks=2),
    "荷物Dが9枚": lambda d: change_job(d, "D", load=9),
    "荷物Bの納期が8:20": lambda d: change_job(d, "B", due=500),
    "トラックが3台で、どの納期も20分早い": lambda d: later(replace(d, trucks=3), -20),
    "トラックが3台、積載量が6枚で、荷物Fの納期が9:00": lambda d: change_job(
        replace(d, trucks=3, capacity=6), "F", due=540
    ),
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
    """荷物の数と、1台が運ぶ数の上限を変えて、書き出しと求解の時間を測る。"""
    limit, count, sample = item
    data = random_day(random.Random(SEED + 1000 * count + sample), count)
    data = replace(data, max_jobs=limit)
    row = {"max_jobs": limit, "jobs": count, "sample": sample}
    started = time.perf_counter()
    row["routes"] = len(list_routes(data))
    row["list_seconds"] = time.perf_counter() - started
    try:
        found = solve(data, limit_s=LIMIT_S)
    except ValueError:
        return row | {"status": "上限超え"}
    return row | {"status": found.status, "seconds": found.seconds}


JOBS = {
    "scaling": (
        scaling,
        [
            (m, n, k)
            for m, ns in ((3, (12, 16, 20)), (4, (8, 12, 16, 20)))
            for n in ns
            for k in (0, 1, 2)
        ],
    ),
    "stages": (stage, RULES),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "size": (by_size, [(n, k) for n in SIZES for k in range(10)]),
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
