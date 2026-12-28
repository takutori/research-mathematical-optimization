"""条件を変えて、結果・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .build_data import change, region
from .diagnose import diagnose
from .solver import RELAX, ROOT, audit, current_rule, read_data, solve

SEED = 20261228
# 1件が Gurobi の4スレッドを使うので、合計はコア数より少なくする。
WORKERS = 5


def scenario(number):
    """乱数で変えた一つの条件を解き、提案・現行ルール・診断を行にする。"""
    data = change(read_data(), random.Random(SEED + number))
    started = time.perf_counter()
    found = solve(data)
    reason = diagnose(data) if found.status == "実行不能" else None
    response = time.perf_counter() - started
    opened, share = current_rule(data)
    ruled = audit(data, opened, share)
    row = {
        "scenario": number,
        "demand_t": sum(c.demand for c in data.customers.values()),
        "rate": data.rate,
        "limit_km": data.limit_km,
        "closed": next((j for j in read_data().sites if j not in data.sites), ""),
        "status": found.status,
        "same_sites": solve(data, opened=opened).value,
        "rule": ruled["value"],
        "rule_ok": not ruled["problems"],
        "value": found.value,
        "bound": found.bound,
        "solve_seconds": found.seconds,
        "response_seconds": response,
    }
    if reason:
        row["causes"] = ";".join(reason.causes)
        for name, need in reason.needs.items():
            row[f"need_{name}"] = need[0] if isinstance(need, tuple) else need
    else:
        checked = audit(data, found.opened, found.share)
        row["audit_ok"] = not checked["problems"] and abs(checked["value"] - found.value) < 1
        row["count"] = len(found.opened)
        row["opened"] = ";".join(found.opened)
        row["split"] = solve(data, split=True).value
        row["relaxed_strong"] = solve(data, relaxed=True).value
        row["relaxed_weak"] = solve(data, relaxed=True, strong=False).value
    return row


def counts(item):
    """倉庫の数を決めて解き、固定費と運賃に分ける。free は、上限と距離の要望がない場合。"""
    count, free = item
    data = read_data()
    if free:
        total = sum(c.demand for c in data.customers.values())
        sites = {j: replace(s, capacity=total) for j, s in data.sites.items()}
        data = replace(data, sites=sites, limit_km=9999)
    found = solve(data, count=count)
    row = {"free": free, "count": count, "status": found.status}
    if found.opened:
        checked = audit(data, found.opened, found.share)
        row |= {k: checked[k] for k in ("fixed", "freight", "value")}
        row["opened"] = ";".join(found.opened)
    return row


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    data = read_data()
    if factor == "運賃":
        data = replace(data, rate=level)
    elif factor == "距離の上限":
        data = replace(data, limit_km=level)
    elif factor == "量":
        customers = {
            i: replace(c, demand=round(c.demand * level / 100)) for i, c in data.customers.items()
        }
        data = replace(data, customers=customers)
    else:
        sites = {j: replace(s, fixed=round(s.fixed * level / 100)) for j, s in data.sites.items()}
        data = replace(data, sites=sites)
    found = solve(data)
    return {
        "factor": factor,
        "level": level,
        "status": found.status,
        "value": found.value,
        "count": len(found.opened) if found.opened else None,
        "opened": ";".join(found.opened),
        "split": solve(data, split=True).value,
    }


LEVELS = {
    "運賃": range(10, 130, 10),
    "距離の上限": range(120, 280, 10),
    "量": range(50, 170, 10),
    "固定費": range(25, 325, 25),
}


def drift(number):
    """量が見込みから外れたとき、基本条件で選んだ倉庫のままで済むかを調べる。"""
    data = read_data()
    plan = solve(data)
    rng = random.Random(SEED + number)
    spread = (0.1, 0.2, 0.3)[number % 3]
    customers = {
        i: replace(c, demand=max(1, round(c.demand * rng.uniform(1 - spread, 1 + spread))))
        for i, c in data.customers.items()
    }
    actual = replace(data, customers=customers)
    return {
        "spread": spread,
        "sample": number // 3,
        "demand_t": sum(c.demand for c in customers.values()),
        "same_pairs_ok": not audit(actual, plan.opened, plan.share)["problems"],
        "planned": solve(actual, opened=plan.opened).value,
        "best": solve(actual).value,
    }


def troubles():
    """診断を試す条件を並べる。"""
    data = read_data()

    def without(*names):
        return {j: s for j, s in data.sites.items() if j not in names}

    def scaled(times):
        return {
            i: replace(c, demand=round(c.demand * times)) for i, c in data.customers.items()
        }

    big = data.customers | {"東京": replace(data.customers["東京"], demand=2000)}
    yield "郡山倉庫が使えない", replace(data, sites=without("郡山倉庫"))
    yield "東京の量が2,000トンになる", replace(data, customers=big)
    yield "量が全体に2.7倍になる", replace(data, customers=scaled(2.7))
    yield "距離の上限が120 kmになる", replace(data, limit_km=120)
    yield "静岡倉庫が使えず、上限が150 kmになる", replace(
        data, sites=without("静岡倉庫"), limit_km=150
    )


def trouble(item):
    """届け方が作れなくなる代表的な条件を診断する。"""
    name, data = item
    found = solve(data)
    row = {"case": name, "status": found.status}
    if found.status == "実行不能":
        reason = diagnose(data)
        row["causes"] = ";".join(reason.causes)
        for relax, need in reason.needs.items():
            row[f"need_{relax}"] = need[0] if isinstance(need, tuple) else need
        row["message"] = reason.message()
    return row


def scaling(item):
    """得意先の数と能力の余裕を変え、二つの式で求解時間を比べる。"""
    size, slack, sample = item
    data = region(random.Random(SEED + 1000 * size + sample), size, 10, slack)
    row = {"customers": size, "slack": slack, "sample": sample}
    for name, strong in (("strong", True), ("weak", False)):
        found = solve(data, strong=strong, limit_s=5)
        loose = solve(data, strong=strong, relaxed=True)
        row |= {
            f"{name}_status": found.status,
            f"{name}_value": found.value,
            f"{name}_bound": found.bound,
            f"{name}_seconds": found.seconds,
            f"{name}_relaxed": loose.value,
        }
    return row


def main():
    """すべての検証を行い、結果を output/ に保存する。"""
    started = time.perf_counter()
    jobs = [(c, s, n) for c in (20, 40, 80, 160) for s in (4, 1.5) for n in range(5)]
    with ProcessPoolExecutor(WORKERS) as pool:
        tables = {
            "counts": pool.map(counts, [(n, f) for f in (False, True) for n in range(1, 9)]),
            "sweep": pool.map(sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
            "scenarios": pool.map(scenario, range(200)),
            "drift": pool.map(drift, range(90)),
            "trouble": pool.map(trouble, troubles()),
            "scaling": pool.map(scaling, jobs),
        }
        tables = {name: list(rows) for name, rows in tables.items()}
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
        "relax": list(RELAX),
        "seconds": round(time.perf_counter() - started, 1),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
