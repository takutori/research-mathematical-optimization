"""条件を変えて、結果・実行不能・計算時間を検証する。"""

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

from .build_data import sample
from .diagnose import bounds, diagnose
from .rule import current_rule
from .solver import (
    RELAX,
    ROOT,
    Data,
    audit,
    build_model,
    conflicts,
    first_fit,
    read_data,
    solve,
)

SEED = 20261227
WORKERS = 5
# Gurobi の制限版で解ける、変数と制約の数の上限。
LIMIT = 2000


def size(data, **options):
    """モデルの変数と制約の数を返す。"""
    model = build_model(data, **options)[0]
    model.update()
    return model.NumVars, model.NumConstrs


def clique(data):
    """どの2件も同時に作れない注文の集まりのうち、最大のものの件数を返す。"""
    graph = nx.Graph(conflicts(data))
    return max(map(len, nx.find_cliques(graph)), default=1)


def scenarios(_, count=200):
    """乱数で変えた条件ごとに、提案・現行ルール・診断を記録する。並行して解く。"""
    rng, cases = random.Random(SEED), []
    for number in range(count):
        data = sample(
            rng,
            rng.randint(28, 42),
            rng.choice((4, 5, 6)),
            share=rng.uniform(0.1, 0.35),
            urgent=rng.uniform(0.1, 0.6),
        )
        broken = rng.choice(list(data.jigs)) if rng.random() < 0.25 else None
        if broken:
            data = replace(data, jigs=data.jigs | {broken: data.jigs[broken] - 1})
        cases.append((number, broken, data))
    with ProcessPoolExecutor(WORKERS) as pool:
        return list(pool.map(scenario, cases))


def scenario(item):
    """一つの条件を解き、提案・現行ルール・診断を行にする。"""
    number, broken, data = item
    started = time.perf_counter()
    found = solve(data, time_limit_s=10)
    reason = diagnose(data, time_limit_s=5) if found.status == "実行不能" else None
    response = time.perf_counter() - started
    ruled = audit(data, current_rule(data))
    row = {
        "scenario": number,
        "orders": len(data.orders),
        "machines": data.machines,
        "broken": broken or "",
        "broken_left": data.jigs[broken] if broken else None,
        "status": found.status,
        "used": found.used,
        "solve_seconds": found.seconds,
        "response_seconds": response,
        "rule_used": ruled["used"],
        "rule_ok": not ruled["problems"],
    }
    if found.plan:
        row["audit_ok"] = not audit(data, found.plan)["problems"]
        row["bound_simple"] = max(bounds(data).values())
        row["bound_clique"] = clique(data)
        row["lp_grouped"] = solve(data, linear=True).used
        if max(size(data, pairwise=True)) <= LIMIT:
            row["lp_pairwise"] = solve(data, linear=True, pairwise=True).used
    if reason:
        text = " ".join(reason.causes)
        row["cause_machine"] = "機械は" in text
        row["cause_jig"] = "治具は" in text
        row["cause_mixed"] = not text
        for name in RELAX:
            need = reason.need[name]
            row[f"need_{name}"] = sum(need.extra.values()) if need.extra else None
            row[f"status_{name}"] = need.status
    return row


def record(data, **note):
    """1条件を解き、枠の数を行にする。"""
    found = solve(data)
    ruled = audit(data, current_rule(data))
    return {
        **note,
        "status": found.status,
        "used": found.used,
        "rule_used": ruled["used"],
        "rule_ok": not ruled["problems"],
        "solve_seconds": found.seconds,
    }


def grid(_, samples=10):
    """注文の数と機械の台数を組み合わせて変える。"""
    return [
        record(
            sample(random.Random(SEED + n), count, machines),
            orders=count,
            machines=machines,
            sample=n,
        )
        for count in (24, 30, 36, 42, 48)
        for machines in (3, 4, 5, 6, 8)
        for n in range(samples)
    ]


def urgency(_, samples=20):
    """納期の付く注文の割合を変える。"""
    return [
        record(sample(random.Random(SEED + n), 36, urgent=share), urgent=share, sample=n)
        for share in (0, 0.2, 0.4, 0.6, 0.8, 1)
        for n in range(samples)
    ]


def mixture(_, samples=20):
    """荒削りと精密の割合を変える。納期は付けない。"""
    return [
        record(sample(random.Random(SEED + n), 36, share=share, urgent=0), share=share, sample=n)
        for share in (0, 0.1, 0.2, 0.3, 0.4, 0.5)
        for n in range(samples)
    ]


def investment(data):
    """基本条件で、機械か治具を増やしたときの枠の数を求める。"""
    cases = {"今のまま": data}
    for more in (1, 2):
        cases[f"機械を{more}台"] = replace(data, machines=data.machines + more)
    for jig, copies in data.jigs.items():
        cases[f"{jig}を1個"] = replace(data, jigs=data.jigs | {jig: copies + 1})
        cases[f"機械1台と{jig}を1個"] = replace(
            cases[f"{jig}を1個"], machines=data.machines + 1
        )
    return [record(case, change=name) for name, case in cases.items()]


def scaling(_, limit=10):
    """注文を増やし、条件の書き方ごとに求解時間を比べる。並行して解く。"""
    cases = [
        (count, n, pairwise, ordered, limit)
        for count in (12, 16, 20, 24, 28, 32, 40, 50, 60)
        for n in range(5)
        for pairwise in (False, True)
        for ordered in (True, False)
    ]
    with ProcessPoolExecutor(WORKERS) as pool:
        return [row for row in pool.map(scale, cases) if row]


def scale(item):
    """一つの規模の入力を解き、大きさと時間を行にする。制限版の上限を超えれば None。"""
    count, n, pairwise, ordered, limit = item
    data = sample(random.Random(SEED + n), count, machines=8, urgent=0)
    data = replace(data, slots=max(first_fit(data, data.orders).values()))
    options = {"pairwise": pairwise, "ordered": ordered}
    variables, constraints = size(data, **options)
    if max(variables, constraints) > LIMIT:
        return None
    found = solve(data, time_limit_s=limit, **options)
    return {
        "orders": count,
        "sample": n,
        **options,
        "variables": variables,
        "constraints": constraints,
        "status": found.status,
        "used": found.used,
        "bound": found.bound,
        "solve_seconds": found.seconds,
    }


def irregular(_, limit=10):
    """競合に規則がないときの求解時間を、注文の数を変えて調べる。並行して解く。"""
    cases = [
        (count, n, ordered, limit)
        for count in (16, 20, 24, 28)
        for n in range(5)
        for ordered in (True, False)
    ]
    with ProcessPoolExecutor(WORKERS) as pool:
        return [row for row in pool.map(random_graph, cases) if row]


def random_graph(item):
    """どの2件も確率0.5で同時に作れない入力を解く。制限版の上限を超えれば None。

    2件が競合することを、その2件だけが使う1個の治具で表す。機械と納期の制約は効かせない。
    """
    count, n, ordered, limit = item
    rng = random.Random(SEED + n)
    names = [f"M{i:02}" for i in range(count)]
    edges = [(a, b) for a in names for b in names if a < b and rng.random() < 0.5]
    jigs = {i: tuple(f"{a}-{b}" for a, b in edges if i in (a, b)) for i in names}
    data = Data(
        {i: (jigs[i], None, "ふつう") for i in names}, {f"{a}-{b}": 1 for a, b in edges}, count, 1
    )
    greedy = max(first_fit(data, sorted(names, key=lambda i: -len(jigs[i]))).values())
    data = replace(data, slots=greedy)
    variables, constraints = size(data, ordered=ordered)
    if max(variables, constraints) > LIMIT:
        return None
    found = solve(data, time_limit_s=limit, ordered=ordered)
    return {
        "orders": count,
        "sample": n,
        "ordered": ordered,
        "variables": variables,
        "constraints": constraints,
        "status": found.status,
        "used": found.used,
        "bound": found.bound,
        "greedy": greedy,
        "bound_clique": clique(data),
        "solve_seconds": found.seconds,
    }


PARTS = {
    f.__name__: f for f in (scenarios, grid, urgency, mixture, investment, scaling, irregular)
}


def main(names):
    """選んだ検証を順に行い、output/ に保存する。

    Parameters
    ----------
    names : list of str
        検証の名前。空なら全部。
    """
    data = read_data()
    (ROOT / "output").mkdir(exist_ok=True)
    for name in names or PARTS:
        started = time.perf_counter()
        table = pd.DataFrame(PARTS[name](data))
        path = ROOT / f"output/evaluation_{name}.csv"
        table.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\n")
        print(name, len(table), "件", round(time.perf_counter() - started, 1), "秒")
    environment = {
        "python": platform.python_version(),
        "gurobi": ".".join(map(str, gurobipy.gurobi.version())),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "threads": 4,
        "workers": WORKERS,
        "seed": SEED,
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
