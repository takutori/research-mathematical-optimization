"""条件を変えて、結果・使っていない期間での成績・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from statistics import NormalDist, fmean, stdev

import gurobipy
import pandas as pd

from .diagnose import diagnose
from .report import PLAN_WEEK, TEST_WEEKS
from .simulate import NOW_DAYS, Adaptive, Current, cost, run
from .solver import (
    AMOUNT,
    DAYS,
    HORIZON,
    LEVEL,
    ROOT,
    WEEK,
    Scenario,
    audit,
    read_data,
    scenarios,
    solve,
    stop_path,
)

SEED = 20261228
WORKERS = 10
# 仕入れが止まる日を変えて確かめる回数。
PATHS = 6


def normal_scenarios(demand, week, s, count, seed=0):
    """曜日ごとの平均と標準偏差から、独立な正規分布でシナリオを作る。引数は scenarios と同じ。"""
    rng = random.Random(seed)
    first = max(0, week - count - 2)
    dists = []
    for k in range(WEEK):
        values = [demand[w * WEEK + k] for w in range(first, week)]
        dists.append(NormalDist(fmean(values), stdev(values)))

    def draw(k):
        return max(0.0, rng.gauss(dists[k].mean, dists[k].stdev))

    return [
        Scenario(
            tuple(draw(t % WEEK) for t in range(HORIZON)),
            tuple(draw(WEEK - 1 - j) for j in range(WEEK)),
            stop_path(HORIZON, s, rng),
        )
        for _ in range(count)
    ]


def shuffled_scenarios(demand, week, s, count, seed=0):
    """過去の同じ曜日の記録から、1日ずつ独立に選んでシナリオを作る。引数は scenarios と同じ。"""
    rng = random.Random(seed)
    first = max(0, week - count - 2)

    def draw(k):
        return demand[rng.randrange(first, week) * WEEK + k]

    return [
        Scenario(
            tuple(draw(t % WEEK) for t in range(HORIZON)),
            tuple(draw(WEEK - 1 - j) for j in range(WEEK)),
            stop_path(HORIZON, s, rng),
        )
        for _ in range(count)
    ]


def calm_scenarios(demand, week, s, count, seed=0):
    """仕入れが止まらないと思って作るシナリオ。引数は scenarios と同じ。"""
    return scenarios(demand, week, replace(s, stop_start=0.0), count, seed)


def average(costs):
    """辞書の並びを、項目ごとに平均する。"""
    return {k: float(fmean(c[k] for c in costs)) for k in costs[0]}


def trial(item):
    """計画を作り、計画上の費用と、使っていない期間での費用を求める。

    Parameters
    ----------
    item : tuple
        (検証名, 値, 変える条件, 使い方)。使い方には lags、kind、count、make、days を書ける。

    Returns
    -------
    dict
        plan_ が付く列は計画上、付かない列は使っていない期間の値。cheaper と fewer は、仕入れの
        止まり方 PATHS 通りのうち、今のやり方より費用と不足が小さかった数。
    """
    name, level, changes, use = item
    demand, s = read_data()
    actual = replace(s, **changes)
    s = replace(actual, rate=use.get("rate", actual.rate))
    lags, kind = use.get("lags", 1), use.get("kind", LEVEL)
    count, make = use.get("count", 52), use.get("make", scenarios)
    futures = make(demand, PLAN_WEEK, s, count)
    found = solve(futures, s, lags, kind, days=use.get("days"))
    row = {"test": name, "level": level, "status": found.status}
    if found.status != "最適":
        return row
    days = found.rule.days
    policy = Adaptive(demand, s, days, found.start, lags, kind, count, make)
    logs = [run(demand, actual, policy, PLAN_WEEK, TEST_WEEKS, n) for n in range(PATHS)]
    costs = [cost(log, actual, days) for log in logs]
    now = [
        cost(run(demand, actual, Current(), PLAN_WEEK, TEST_WEEKS, n), actual, NOW_DAYS)
        for n in range(PATHS)
    ]
    return (
        row
        | {
            "days": "".join(DAYS[k] for k in days),
            "start": found.start,
            "plan_value": found.value,
            "plan_rate": audit(futures, s, found.rule, found.start)["rate"],
        }
        | average(costs)
        | {
            "loosened_weeks": policy.failed / PATHS,
            "cheaper": sum(a["合計"] < b["合計"] for a, b in zip(costs, now, strict=True)),
            "fewer": sum(a["rate"] < b["rate"] for a, b in zip(costs, now, strict=True)),
        }
    )


def present(item):
    """今のやり方を、同じ期間と同じ止まり方で確かめる。"""
    level, changes = item
    demand, s = read_data()
    s = replace(s, **changes)
    logs = [run(demand, s, Current(), PLAN_WEEK, TEST_WEEKS, n) for n in range(PATHS)]
    return {"level": level} | average([cost(log, s, NOW_DAYS) for log in logs])


def trials():
    """使っていない期間で確かめる計画を並べる。"""
    for lags in range(7):
        yield "見る日数", lags, {}, {"lags": lags}
    for lags in (1, 3, 6):
        yield "発注量のルール", lags, {}, {"lags": lags, "kind": AMOUNT, "days": NOW_DAYS}
    for rate in (0.005, 0.01, 0.015, 0.02, 0.03, 0.05):
        yield "計画での不足の上限", 100 * rate, {}, {"rate": rate}
    for count in (5, 10, 20, 30, 40, 52):
        yield "シナリオの数", count, {}, {"count": count}
    for start in (0.0, 0.01, 0.02, 0.04):
        yield "止まる確率（考えに入れる）", 100 * start, {"stop_start": start}, {}
        use = {"make": calm_scenarios}
        yield "止まる確率（考えに入れない）", 100 * start, {"stop_start": start}, use
    yield "需要の作り方", "過去の記録", {}, {}
    yield "需要の作り方", "正規分布", {}, {"make": normal_scenarios}
    for name, make in (("正規分布", normal_scenarios), ("1日ずつ独立", shuffled_scenarios)):
        yield "需要の作り方", f"{name}（月水金に固定）", {}, {"make": make, "days": NOW_DAYS}


LEVELS = {
    "納品1回の費用": ("delivery", (0, 500, 1000, 2500, 5000, 10000, 20000)),
    "保管の費用": ("holding", (5, 10, 20, 30, 50, 80)),
    "品切れの費用": ("shortage", (50, 100, 200, 300, 500, 1000)),
    "冷凍庫の上限": ("freezer", (60, 80, 100, 120, 140, 160, 180, 220)),
    "トラックの上限": ("truck", (90, 100, 110, 120, 140, 160, 180)),
    "止まる確率": ("stop_start", (0, 0.01, 0.02, 0.03, 0.04, 0.06)),
}


def sweep(item):
    """一つの条件だけを変えて計画する。納品1回の費用を変えるときだけ、納品を週6回まで許す。"""
    factor, level = item
    demand, s = read_data()
    s = replace(s, **{LEVELS[factor][0]: level})
    if factor == "納品1回の費用":
        s = replace(s, max_days=WEEK)
    found = solve(scenarios(demand, PLAN_WEEK, s), s, 1)
    row = {"factor": factor, "level": level, "status": found.status, "value": found.value}
    if found.rule:
        row |= {"days": "".join(DAYS[k] for k in found.rule.days), "start": found.start}
        row |= found.parts
    return row


def change(rng):
    """費用と条件を、乱数で変える。"""
    _, s = read_data()
    return replace(
        s,
        holding=rng.choice((15, 30, 60)),
        shortage=rng.choice((150, 300, 600)),
        delivery=rng.choice((1000, 2500, 5000)),
        truck=rng.randint(80, 200),
        freezer=rng.randint(80, 240),
        max_days=rng.randint(1, 4),
        rate=rng.choice((0.01, 0.03, 0.05)),
        stop_start=rng.choice((0.0, 0.01, 0.02, 0.04)),
    )


def condition(number):
    """乱数で変えた一つの条件を解き、必要なら原因を調べる。"""
    rng = random.Random(SEED + number)
    demand, _ = read_data()
    s = change(rng)
    # 計画を立てる週も変え、過去のいろいろな時期で試す。
    futures = scenarios(demand, rng.randint(56, 104), s)
    started = time.perf_counter()
    found = solve(futures, s, 1)
    report = diagnose(futures, s) if found.status == "実行不能" else None
    row = {
        "scenario": number,
        **vars(s),
        "status": found.status,
        "value": found.value,
        "response_seconds": time.perf_counter() - started,
    }
    if report:
        row |= {f"need_{name}": need for name, need in report.needs.items()}
        return row | {"causes": " ".join(report.causes)}
    checked = audit(futures, s, found.rule, found.start)
    row["days"] = "".join(DAYS[k] for k in found.rule.days)
    row["audit_ok"] = not checked["problems"] and abs(checked["value"] - found.value) < 0.1
    return row


TROUBLES = {
    "納品が週1回までになる": {"max_days": 1},
    "トラックが80ケースになる": {"truck": 80},
    "冷凍庫が90ケースになる": {"freezer": 90},
    "不足を0.5%までにする": {"rate": 0.005},
    "仕入れが1日6%の確率で止まり始める": {"stop_start": 0.06},
}


def trouble(name):
    """計画が立たなくなりそうな条件を診断する。"""
    demand, s = read_data()
    s = replace(s, **TROUBLES[name])
    futures = scenarios(demand, PLAN_WEEK, s)
    found = solve(futures, s, 1)
    row = {"case": name, "status": found.status, "value": found.value}
    if found.status == "実行不能":
        report = diagnose(futures, s)
        row |= {f"need_{relax}": need for relax, need in report.needs.items()}
        row["message"] = report.message()
    return row


def scaling(item):
    """シナリオと見る日数を変え、41通りの曜日を調べ終わるまでの時間を測る。"""
    count, lags = item
    demand, s = read_data()
    started = time.perf_counter()
    solve(scenarios(demand, 100, s, count), s, lags)
    return {"scenarios": count, "lags": lags, "seconds": time.perf_counter() - started}


def main():
    """すべての検証を行い、結果を output/ に保存する。"""
    started = time.perf_counter()
    # 時間は、他の計算と重ならないように、先に一つずつ測る。
    tables = {"scaling": [scaling((c, n)) for c in (10, 20, 30, 40, 52) for n in (1, 6)]}
    with ProcessPoolExecutor(WORKERS) as pool:
        jobs = {
            "trials": pool.map(trial, list(trials())),
            "present": pool.map(
                present, [(100 * v, {"stop_start": v}) for v in (0.0, 0.01, 0.02, 0.04)]
            ),
            "sweep": pool.map(sweep, [(f, v) for f, (_, vs) in LEVELS.items() for v in vs]),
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
        "paths": PATHS,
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
