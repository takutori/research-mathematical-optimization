"""条件を変えて、結果・出荷のずれ・実行不能・計算時間を検証する。"""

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
from .solver import ROOT, audit, read_data, solve, stagewise

SEED = 20261228
WORKERS = 6


def scale(data, stage=None, **rates):
    """品目の setup_yen などを、同じ倍率にする。stage を書けば、その工程の品目だけ。"""
    items = {
        p: replace(v, **{k: getattr(v, k) * r for k, r in rates.items()})
        if stage in (None, v.stage)
        else v
        for p, v in data.items.items()
    }
    return replace(data, items=items)


def ship(data, rate):
    """出荷量を、どの日も同じ倍率にする。1個単位に丸める。"""
    return replace(
        data, demand={p: tuple(round(n * rate) for n in v) for p, v in data.demand.items()}
    )


def room(data, stage, rate, days=None):
    """工程の作業時間を、指定した日だけ、同じ倍率にする。日を省くと全日。"""
    row = data.capacity[stage]
    new = tuple(v * rate if days is None or t in days else v for t, v in enumerate(row))
    return replace(data, capacity=data.capacity | {stage: new})


CHANGES = {
    "出荷量": ship,
    "段取りの費用": lambda d, r: scale(d, setup_yen=r),
    "段取りの時間": lambda d, r: scale(d, setup_minutes=r),
    "保管の費用": lambda d, r: scale(d, holding=r),
    "組立の作業時間": lambda d, r: room(d, "組立", r),
    "塗装の作業時間": lambda d, r: room(d, "塗装", r),
    "プレスの作業時間": lambda d, r: room(d, "プレス", r),
}
RATES = (25, 50, 75, 100, 150, 200, 400)
ROOMS = (60, 70, 80, 90, 100, 110, 125)
LEVELS = {
    "出荷量": (60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160),
    "段取りの費用": RATES,
    "段取りの時間": (0, 25, 50, 75, 100, 125, 150, 200),
    "保管の費用": RATES,
    "組立の作業時間": ROOMS,
    "塗装の作業時間": ROOMS,
    "プレスの作業時間": ROOMS,
}


def compare(data, found):
    """全体で決めた結果 found を、工程ごとに決める計画と並べる。"""
    row = {"status": found.status, "value": found.value, "bound": found.bound}
    if found.make:
        checked = audit(data, found.make)
        row |= {
            "setup": checked["setup"],
            "holding": checked["holding"],
            "setups": len(found.make),
            "audit_ok": not checked["problems"] and abs(checked["value"] - found.value) < 0.1,
        }
    now, failed = stagewise(data, limit_s=10)
    row |= {"stage_failed": failed, "stage_value": None if failed else audit(data, now)["value"]}
    return row


def sweep(item):
    """一つの条件だけを変えて解く。level は、基本条件を100とした割合。"""
    factor, level = item
    data = CHANGES[factor](read_data(), level / 100)
    return {"factor": factor, "level": level} | compare(data, solve(data))


def change(data, rng):
    """出荷の日、費用、段取りの時間、作業時間を、乱数で変える。"""
    demand = {}
    for p, row in data.demand.items():
        days = list(row)
        rng.shuffle(days)
        rate = rng.uniform(0.7, 1.7)
        demand[p] = tuple(round(n * rate) for n in days)
    data = replace(data, demand=demand)
    data = scale(data, setup_yen=rng.uniform(0.5, 2), setup_minutes=rng.uniform(0.5, 1.5))
    for stage in data.capacity:
        data = room(data, stage, rng.uniform(0.75, 1.1))
    return data


def condition(number):
    """乱数で変えた一つの条件を解き、工程ごとに決める計画と比べ、必要なら原因を調べる。"""
    data = change(read_data(), random.Random(SEED + number))
    started = time.perf_counter()
    found = solve(data)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "response_seconds": time.perf_counter() - started}
    row |= compare(data, found)
    if report:
        for name, need in report.needs.items():
            row[f"need_{name}"] = need[0] if isinstance(need, tuple) else need
        row["causes"] = " ".join(report.causes)
    return row


def surprise(width):
    """計画を決めたあとで、日ごとの出荷量が ±width% ずれたとき、足りなくなる割合を調べる。

    「余分を半日分持つ」は、製品の始めの在庫を、1日の平均の出荷の半分だけ多くした場合。
    """
    data, rng = read_data(), random.Random(SEED)
    plan = solve(data).make
    extra = {p: round(sum(v) / data.days / 2) for p, v in data.demand.items()}
    cases = {
        "全体で決める": (plan, {}),
        "工程ごとに決める": (stagewise(data)[0], {}),
        "余分を半日分持つ": (plan, extra),
    }
    count, short = 2000, dict.fromkeys(cases, 0)
    for _ in range(count):
        demand = {
            p: [round(n * rng.uniform(1 - width / 100, 1 + width / 100)) for n in v]
            for p, v in data.demand.items()
        }
        for name, (make, more) in cases.items():
            for p, row in demand.items():
                left, lowest = data.items[p].start + more.get(p, 0), 0
                for t, n in enumerate(row):
                    left += make.get((p, t), 0) - n
                    lowest = min(lowest, left)
                if lowest < 0:
                    short[name] += 1
                    break
    cost = data.days * sum(data.items[p].holding * n for p, n in extra.items())
    return {"width": width, "extra_yen": cost} | {k: n / count for k, n in short.items()}


TROUBLES = {
    "出荷量がどれも1.5倍になる": lambda d: ship(d, 1.5),
    "塗装が2日目から4日目まで止まる": lambda d: room(d, "塗装", 0, (1, 2, 3)),
    "製品と塗装脚の始めの在庫がない": lambda d: replace(
        d,
        items={
            p: replace(v, start=0) if p in d.demand or p == "塗装脚" else v
            for p, v in d.items.items()
        },
    ),
    "塗装の段取りに2.5倍の時間がかかる": lambda d: scale(d, "塗装", setup_minutes=2.5),
}


def trouble(name):
    """計画が立たなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    found = solve(data)
    row = {"case": name, "status": found.status, "value": found.value}
    if found.status == "実行不能":
        report = diagnose(data)
        for relax, need in report.needs.items():
            row[f"need_{relax}"] = need[0] if isinstance(need, tuple) else need
        row["message"] = report.message()
    return row


def scaling(item):
    """日数を変えて、強い式を足すときと足さないときの、求解時間と下界を測る。"""
    days, sample = item
    base, rng = read_data(), random.Random(SEED + 100 * days + sample)
    demand = {p: tuple(rng.choice(v) for _ in range(days)) for p, v in base.demand.items()}
    capacity = {k: (max(v),) * days for k, v in base.capacity.items()}
    data = replace(base, demand=demand, capacity=capacity)
    row = {"days": days, "sample": sample}
    for name, strong in (("strong", True), ("weak", False)):
        found = solve(data, strong=strong, limit_s=10)
        row |= {f"{name}_status": found.status, f"{name}_seconds": found.seconds}
        if found.value is not None:
            loose = solve(data, strong=strong, continuous=True).value
            row |= {
                f"{name}_value": found.value,
                f"{name}_gap": (found.value - found.bound) / found.value,
                f"{name}_relaxed": loose / found.value,
            }
    return row


def main():
    """すべての検証を行い、結果を output/ に保存する。"""
    started = time.perf_counter()
    # 時間は、他の計算と重ならないように、先に一つずつ測る。
    tables = {"scaling": [scaling((n, k)) for n in (5, 8, 10, 12, 14) for k in range(3)]}
    with ProcessPoolExecutor(WORKERS) as pool:
        jobs = {
            "sweep": pool.map(sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
            "surprise": pool.map(surprise, (0, 5, 10, 15, 20, 30)),
            "scenarios": pool.map(condition, range(100)),
            "trouble": pool.map(trouble, TROUBLES),
        }
        tables |= {name: list(rows) for name, rows in jobs.items()}
    for name, rows in tables.items():
        path = ROOT / f"output/evaluation_{name}.csv"
        pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    record = {
        "seed": SEED,
        "workers": WORKERS,
        "python": sys.version.split()[0],
        "gurobi": ".".join(map(str, gurobipy.gurobi.version())),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "seconds": round(time.perf_counter() - started, 1),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
