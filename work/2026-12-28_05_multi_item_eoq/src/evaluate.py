"""条件を変えて、結果・使う量の見込み違い・実行不能・計算時間を検証する。"""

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
from .solver import ROOT, audit, current_rule, read_data, solve

SEED = 20261228
WORKERS = 6


def scale(data, **rates):
    """全品目の demand、order、holding などを、同じ倍率にする。使う量は1箱以上の整数に丸める。"""

    def value(item, key, rate):
        new = getattr(item, key) * rate
        return max(1, round(new)) if key == "demand" else new

    items = {
        i: replace(v, **{k: value(v, k, r) for k, r in rates.items()})
        for i, v in data.items.items()
    }
    return replace(data, items=items)


def vary(data, factor, level):
    """一つの条件だけを変えた入力を作る。"""
    if factor == "倉庫の広さ":
        return replace(data, floor=level)
    if factor == "受け取れる品目の数":
        return replace(data, receipts=level)
    key = {"発注の費用": "order", "保管の費用": "holding", "使う量": "demand"}[factor]
    return scale(data, **{key: level / 100})


RATES = (25, 50, 75, 100, 150, 200, 400)
LEVELS = {
    "倉庫の広さ": (45, 50, 55, 60, 65, 70, 75, 80, 90, 100, 110, 120, 130),
    "受け取れる品目の数": (2, 3, 4, 5, 6, 7, 8, 14),
    "発注の費用": RATES,
    "保管の費用": RATES,
    "使う量": (60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160),
}


def sweep(item):
    """一つの条件だけを変えて解く。広さでは、全品目が同時に届くとみなす計画とも比べる。"""
    factor, level = item
    data = vary(read_data(), factor, level)
    found = solve(data)
    row = {"factor": factor, "level": level, "status": found.status, "value": found.value}
    if found.value is not None:
        cost = audit(data, found.plan)
        cycles = [t for t, _ in found.plan.values()]
        row |= {"order": cost["order"], "holding": cost["holding"], "peak": cost["peak"]}
        row |= {"cycle": sum(cycles) / len(cycles)}
    if factor == "倉庫の広さ":
        row["together"] = solve(data, shift=False).value
    return row


def misjudged(rate):
    """使う量を rate% と読み違えて間隔を決めたとき、実際に掛かる費用を求める。倉庫は広いとする。"""
    data = replace(read_data(), floor=1e6, receipts=len(read_data().items))
    items = {i: replace(v, demand=v.demand * rate / 100) for i, v in data.items.items()}
    plan = solve(replace(data, items=items)).plan
    actual = sum(data.items[i].cost(t) for i, (t, _) in plan.items())
    a = 1 / (rate / 100) ** 0.5
    return {
        "rate": rate,
        "actual": actual,
        "best": solve(data).value,
        # 間隔を実数で選べるときの、費用の増え方。
        "theory": (a + 1 / a) / 2 - 1,
    }


def change(data, rng):
    """品目ごとの使う量と費用、倉庫、受け取りの条件を、乱数で変える。"""
    items = {
        i: replace(
            v,
            demand=max(1, round(v.demand * rng.uniform(0.6, 1.5))),
            order=round(v.order * rng.uniform(0.5, 2)),
            holding=round(v.holding * rng.uniform(0.5, 2), 1),
        )
        for i, v in data.items.items()
    }
    return replace(data, items=items, floor=rng.randint(50, 110), receipts=rng.randint(4, 8))


def condition(number):
    """乱数で変えた一つの条件を解き、今のやり方と比べ、必要なら原因を調べる。"""
    data = change(read_data(), random.Random(SEED + number))
    started = time.perf_counter()
    found = solve(data)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {
        "scenario": number,
        "floor": data.floor,
        "receipts": data.receipts,
        "need": sum(v.size * v.demand for v in data.items.values()),
        "status": found.status,
        "value": found.value,
        "bound": found.bound,
        "response_seconds": time.perf_counter() - started,
        "rule": audit(data, current_rule(data))["value"],
        "free": sum(min(v.cost(t) for t in data.cycles) for v in data.items.values()),
    }
    if report:
        for name, need in report.needs.items():
            row[f"need_{name}"] = need[0] if isinstance(need, tuple) else need
        return row | {"causes": " ".join(report.causes)}
    if found.plan:
        checked = audit(data, found.plan)
        row["audit_ok"] = not checked["problems"] and abs(checked["value"] - found.value) < 0.1
        row["together"] = solve(data, shift=False).value
    return row


TROUBLES = {
    "倉庫が35 m²になる": lambda d: replace(d, floor=35),
    "受け取りが週1品目までになる": lambda d: replace(d, receipts=1),
    "倉庫が50 m²、受け取りが週4品目までになる": lambda d: replace(d, floor=50, receipts=4),
    "使う量がどれも1.6倍になる": lambda d: scale(d, demand=1.6),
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
    """品目の数を変えて、求解時間を測る。倉庫と受け取りも、品目の数に比例させる。"""
    count, sample = item
    base, rng = read_data(), random.Random(SEED + 100 * count + sample)
    source = list(base.items.values())
    items = {
        f"I{n + 1:02}": replace(
            source[n % len(source)],
            demand=max(1, round(source[n % len(source)].demand * rng.uniform(0.5, 1.5))),
            order=source[n % len(source)].order * rng.uniform(0.7, 1.4),
        )
        for n in range(count)
    }
    need = sum(v.size * v.demand for v in items.values())
    data = replace(base, items=items, floor=1.8 * need, receipts=round(0.43 * count))
    found = solve(data, limit_s=20)
    gap = None if found.value is None else (found.value - found.bound) / found.value
    row = {"items": count, "sample": sample, "status": found.status}
    return row | {"seconds": found.seconds, "gap": gap}


def main():
    """すべての検証を行い、結果を output/ に保存する。"""
    started = time.perf_counter()
    # 時間は、他の計算と重ならないように、先に一つずつ測る。
    tables = {"scaling": [scaling((n, k)) for n in (10, 20, 30, 40, 50, 60) for k in range(3)]}
    with ProcessPoolExecutor(WORKERS) as pool:
        jobs = {
            "sweep": pool.map(sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
            "misjudged": pool.map(misjudged, (25, 50, 70, 80, 90, 100, 110, 120, 150, 200, 400)),
            "scenarios": pool.map(condition, range(200)),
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
