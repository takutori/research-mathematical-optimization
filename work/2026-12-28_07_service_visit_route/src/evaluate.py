"""条件を変えて、結果・遅れ・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .build_data import travel_table
from .diagnose import diagnose
from .solver import (
    RELAX,
    ROOT,
    Customer,
    by_hand,
    distance,
    lunch_place,
    read_data,
    solve,
    timeline,
)

SEED = 20261228
WORKERS = 6


def each(data, change):
    """客先を一つずつ change で作り直す。"""
    return replace(data, customers=tuple(change(v) for v in data.customers))


def widen(data, minutes):
    """約束の時間帯を、前後に minutes 分ずつ広げる。負なら縮め、逆転したら真ん中にそろえる。"""

    def change(v):
        early, late = v.early - minutes, v.late + minutes
        middle = (v.early + v.late) // 2
        return replace(v, early=min(early, middle), late=max(late, middle))

    return each(data, change)


def slower(data, rate):
    """移動時間を rate 倍にする。1分単位に切り上げる。"""
    return replace(
        data,
        travel=tuple(tuple(-int(-n * rate // 1) for n in row) for row in data.travel),
    )


def longer(data, rate):
    """作業時間を rate 倍にする。1分単位に丸める。"""
    return each(data, lambda v: replace(v, minutes=round(v.minutes * rate)))


CHANGES = {
    "終業の時刻": lambda d, v: replace(d, end=d.end + v),
    "約束の幅": widen,
    "移動時間": lambda d, v: slower(d, v / 100),
    "作業時間": lambda d, v: longer(d, v / 100),
    "昼休み": lambda d, v: replace(d, lunch_minutes=v),
}
LEVELS = {
    "終業の時刻": (-120, -90, -60, -30, 0, 30, 60, 90, 120),
    "約束の幅": (-60, -45, -30, -15, 0, 15, 30, 60, 90, 120),
    "移動時間": (50, 75, 90, 100, 110, 125, 150, 175, 200),
    "作業時間": (50, 75, 90, 100, 110, 125, 150),
    "昼休み": (0, 15, 30, 45, 60, 75, 90),
}


def compare(data, found):
    """求めた結果を、モデルを使わない検算と、今のやり方に並べる。"""
    row = {"status": found.status, "points": found.points, "travel": found.travel}
    if found.order:
        problems = timeline(data, found.order, found.lunch)[2]
        same = distance(data, found.order) == found.travel
        row |= {"visits": len(found.order), "audit_ok": not problems and same}
    order, _ = by_hand(data)
    if order:
        row |= {
            "hand_points": sum(data.customers[i - 1].points for i in order),
            "hand_travel": distance(data, order),
            "hand_visits": len(order),
        }
    return row


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    data = CHANGES[factor](read_data(), level)
    return {"factor": factor, "level": level} | compare(data, solve(data))


def random_day(rng, count, must=0.2):
    """基本条件と同じ町で、客先の位置、時間帯、点を乱数で作る。"""
    base = read_data()
    customers = []
    for k in range(count):
        kind = rng.choice(("終日", "午前", "午後", "1時間"))
        begin = rng.randrange(540, 961, 30)
        early, late = {
            "終日": (540, 1020),
            "午前": (540, 690),
            "午後": (780, 990),
            "1時間": (begin, begin + 60),
        }[kind]
        spot = (round(rng.uniform(1, 15), 1), round(rng.uniform(1, 11), 1))
        minutes, points = rng.choice((30, 40, 50, 60)), rng.randint(1, 5)
        customers.append(
            Customer(f"客先{k + 1}", *spot, minutes, early, late, points, rng.random() < must)
        )
    table = travel_table([base.office, *((v.x, v.y) for v in customers)])
    return replace(base, customers=tuple(customers), travel=table)


def condition(number):
    """乱数で作った1日を解き、必要なら原因を調べる。"""
    data = random_day(random.Random(SEED + number), 16)
    started = time.perf_counter()
    found = solve(data)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "response_seconds": time.perf_counter() - started}
    row |= compare(data, found)
    if report:
        row |= {f"need_{k}": v.amount or v.status for k, v in report.needs.items()}
        row["causes"] = " ".join(report.causes)
    return row


def delay(width):
    """移動と作業の時間が、1件ごとに ±width% ずれたときに、約束に遅れる割合を調べる。

    「1割の余裕」は、移動と作業を1割長く見積もって作った計画。順番と昼休みの場所は変えない。
    """
    data, rng = read_data(), random.Random(SEED)
    plans = {}
    for name, assumed in (
        ("提案", data),
        ("1割の余裕", slower(longer(data, 1.1), 1.1)),
    ):
        order = solve(assumed).order
        plans[name] = (order, lunch_place(assumed, order))
    plans["今のやり方"] = by_hand(data)
    count, late, over = 2000, dict.fromkeys(plans, 0), dict.fromkeys(plans, 0)
    size = len(data.customers) + 1
    for _ in range(count):
        rate = [
            [rng.uniform(1 - width / 100, 1 + width / 100) for _ in range(size)]
            for _ in range(size)
        ]
        real = replace(
            data,
            travel=tuple(
                tuple(n * r for n, r in zip(a, b, strict=True))
                for a, b in zip(data.travel, rate, strict=True)
            ),
            customers=tuple(
                replace(v, minutes=v.minutes * rate[i][i]) for i, v in enumerate(data.customers, 1)
            ),
        )
        for name, (order, lunch) in plans.items():
            problems = timeline(real, order, lunch)[2]
            late[name] += any("に" in p and "分遅れる" in p and "営業所" not in p for p in problems)
            over[name] += any("営業所" in p for p in problems)
    row = {"width": width}
    for name, (order, _) in plans.items():
        row[f"points_{name}"] = sum(data.customers[i - 1].points for i in order)
        row[f"late_{name}"], row[f"over_{name}"] = (
            late[name] / count,
            over[name] / count,
        )
    return row


def with_must(data, names):
    """必須の客先を、names だけにする。"""
    return each(data, lambda v: replace(v, must=v.name in names))


TROUBLES = {
    "必須が増えて、東スーパーと老人ホーム丘など5件になる": lambda d: with_must(
        d, ("市民病院", "東スーパー", "駅前銀行", "第一小学校", "老人ホーム丘")
    ),
    "4点以上をすべて必須にする": lambda d: each(d, lambda v: replace(v, must=v.points >= 4)),
    "市民病院が、9時10分までに来てほしいと言う": lambda d: each(
        d, lambda v: replace(v, late=550) if v.name == "市民病院" else v
    ),
    "レストラン南が必須になり、17時からになる": lambda d: each(
        d,
        lambda v: replace(v, early=1020, late=1050, must=True) if v.name == "レストラン南" else v,
    ),
}


def trouble(name):
    """回れなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    found = solve(data)
    row = {"case": name, "status": found.status, "points": found.points}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {f"need_{k}": v.amount or v.status for k, v in report.needs.items()}
        row["message"] = report.message()
    return row


def scaling(item):
    """客先の数を変えて、強い式を足すときと足さないときの、求解時間と上界を測る。"""
    count, sample = item
    data = random_day(random.Random(SEED + 1000 * count + sample), count, must=0)
    row = {"customers": count, "sample": sample}
    for name, strong in (("strong", True), ("weak", False)):
        found = solve(data, strong=strong, limit_s=20 if strong else 5)
        row |= {f"{name}_status": found.status, f"{name}_seconds": found.seconds}
        row[f"{name}_points"] = found.points
        row[f"{name}_relaxed"] = solve(data, strong=strong, continuous=True).bound
    return row


JOBS = {
    "scaling": (scaling, [(n, k) for n in (8, 12, 16, 20, 24) for k in range(3)]),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "delay": (delay, (0, 5, 10, 15, 20, 30)),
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
