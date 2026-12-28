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


def answer(data, limit_s=30):
    """一つの条件を解き、費用の内訳と検算の結果を行にする。"""
    found = solve(data, limit_s=limit_s)
    row = {
        "status": found.status,
        "value": found.value,
        "bound": found.bound,
        "seconds": found.seconds,
    }
    if found.uses:
        checked = audit(data, found.uses, found.routes)
        row |= {k: checked[k] for k in ("collect", "trunk", "deliver")}
        row["audit_ok"] = not checked["problems"] and abs(checked["value"] - found.value) < 1
        row["opened"] = ";".join(found.hubs())
        row["two_or_more"] = sum(len(used) > 1 for used in found.uses.values())
    return row


def scenario(number):
    """乱数で変えた一つの条件を解き、提案・現行ルール・診断を行にする。"""
    data = change(read_data(), random.Random(SEED + number))
    started = time.perf_counter()
    row = answer(data)
    reason = diagnose(data) if row["status"] == "実行不能" else None
    row["response_seconds"] = time.perf_counter() - started
    now = replace(data, hubs=sum(o.now for o in data.offices.values()))
    ruled = audit(now, *current_rule(data))
    row = {
        "scenario": number,
        "cages": sum(data.flows.values()),
        "hubs": data.hubs,
        "links": data.links,
        "trunk_yen": data.trunk,
        "closed": next((k for k in read_data().candidates() if k not in data.candidates()), ""),
        "rule": ruled["value"],
        "rule_ok": not ruled["problems"],
    } | row
    if reason:
        row["causes"] = ";".join(reason.causes)
        for name, need in reason.needs.items():
            row[f"need_{name}"] = need[0] if isinstance(need, tuple) else need
    else:
        row["relaxed"] = solve(data, relaxed=True).value
    return row


def plan(item):
    """ハブの数と、使えるハブの数を変えて解く。"""
    hubs, links = item
    return {"hubs": hubs, "links": links} | answer(replace(read_data(), hubs=hubs, links=links))


def discount(item):
    """ハブの間の費用を変えて解く。hubs は3か所のまま。"""
    trunk, links = item
    return {"trunk_yen": trunk, "links": links} | answer(
        replace(read_data(), trunk=trunk, links=links)
    )


def drift(number):
    """荷物量が見込みから外れたとき、使うハブを変えずに済むかを調べる。"""
    data = read_data()
    uses = solve(data).uses
    rng = random.Random(SEED + number)
    spread = (0.1, 0.3, 0.5)[number % 3]
    flows = {
        pair: max(1, round(n * rng.uniform(1 - spread, 1 + spread)))
        for pair, n in data.flows.items()
    }
    actual = replace(data, flows=flows)
    return {
        "spread": spread,
        "sample": number // 3,
        "planned": solve(actual, uses=uses).value,
        "best": solve(actual).value,
    }


def troubles():
    """診断を試す条件を並べる。"""
    data = read_data()

    def rooms(change):
        return {
            i: replace(o, capacity=change.get(i, o.capacity)) for i, o in data.offices.items()
        }

    more = {pair: round(n * 1.1) for pair, n in data.flows.items()}
    double = {pair: n * 2 for pair, n in data.flows.items()}
    small = {k: replace(data.offices[k], candidate=False) for k in ("東京", "大阪")}
    yield "東京と大阪をハブにできず、荷物が1割増える", replace(
        data, offices=data.offices | small, flows=more
    )
    yield "荷物が2倍になる", replace(data, flows=double)
    even = rooms(dict.fromkeys(data.candidates(), 650))
    yield "どのハブも650台までで、使えるのは1か所", replace(data, offices=even, links=1)
    yield "ハブを7か所置きたい", replace(data, hubs=7)


def trouble(item):
    """運び方が作れなくなる代表的な条件を診断する。"""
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
    """営業所の数と能力の余裕を変え、求解時間を比べる。小さいときは二つの式も比べる。"""
    size, slack, sample = item
    data = region(random.Random(SEED + 100 * size + sample), size, 6, 3, 2, slack)
    row = {"offices": size, "slack": slack or "なし", "sample": sample} | answer(data, 10)
    row["relaxed"] = solve(data, relaxed=True).value
    if size == 6:
        paths = solve(data, form="paths")
        row["paths_value"], row["paths_seconds"] = paths.value, paths.seconds
        row["paths_relaxed"] = solve(data, form="paths", relaxed=True).value
    return row


def main():
    """すべての検証を行い、結果を output/ に保存する。"""
    started = time.perf_counter()
    grid = [(p, r) for p in range(2, 7) for r in range(1, min(p, 4) + 1)]
    jobs = [(n, s, k) for n in (6, 9, 12, 15) for s in (None, 1.2) for k in range(5)]
    with ProcessPoolExecutor(WORKERS) as pool:
        tables = {
            "plan": pool.map(plan, grid),
            "discount": pool.map(discount, [(t, r) for t in range(0, 21, 2) for r in (1, 2)]),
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
