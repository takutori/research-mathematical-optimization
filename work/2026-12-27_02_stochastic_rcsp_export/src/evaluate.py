"""条件を変えて繰り返し解き、計算時間・結果・実行不能を検証する。"""

import csv
import json
import os
import platform
import random
from collections import defaultdict
from dataclasses import dataclass, replace
from statistics import NormalDist, median
from time import perf_counter

import numpy as np

from .build_data import build, true_distributions
from .diagnose import diagnose
from .solver import ROOT, Service, departure, evaluate, read_services, search, solve

SEED = 20261227
TARGETS = (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99)


@dataclass(frozen=True)
class Scenario:
    """一回の出荷依頼で変わる条件。closed は使えない拠点。"""

    id: int
    start_day: int
    due_day: int
    co2_limit: int
    target: float
    closed: tuple[str, ...]


def make_scenarios(count=200, seed=SEED):
    """再現できる乱数で、日々の出荷依頼を模した条件を作る。

    Parameters
    ----------
    count : int
        作る件数。
    seed : int
        乱数の種。

    Returns
    -------
    list of Scenario
        出荷曜日7通り、猶予20〜45日、排出枠4通り、目標4通り、休止0〜2拠点。
        分布は演習用の仮定で、実績ではない。
    """
    rng = random.Random(seed)
    sites = ["K1", "K2", "K3", "P1", "P2", "P3", "P4", "G1", "G2", "G3"]
    result = []
    for n in range(1, count + 1):
        start = rng.randint(0, 6)
        result.append(
            Scenario(
                n,
                start,
                start + rng.randint(20, 45),
                rng.choice([1900, 3000, 8000, 50000]),
                rng.choice([0.8, 0.9, 0.95, 0.99]),
                tuple(sorted(rng.sample(sites, rng.randint(0, 2)))),
            )
        )
    return result


def available(services, closed):
    """休止拠点へ向かうサービスを除く。

    Parameters
    ----------
    services : list of Service
        元のサービス。
    closed : iterable of str
        休止拠点。

    Returns
    -------
    list of Service
        使えるサービス。
    """
    blocked = {f"{site}_in" for site in closed}
    return [s for s in services if s.to_state not in blocked]


def average_plan(services, start_day, due_day, co2_limit):
    """現行ルール。平均日数どおりに進むとみなし、納期に間に合う最安案を選ぶ。

    Parameters
    ----------
    services : list of Service
        所要日数の分布が付いたサービス。
    start_day : int
        出荷できる日。
    due_day : int
        納期の日。
    co2_limit : float
        排出量の上限（kg）。

    Returns
    -------
    Plan or None
        ばらつきを含む元の分布で、費用と遵守確率を計算し直した手配。
    """
    fixed = [
        replace(s, durations=((round(sum(d * p for d, p in s.durations)), 1.0),))
        for s in services
    ]
    plan = solve(fixed, start_day, due_day, co2_limit, 1.0)
    return plan and evaluate(services, plan.ids, start_day, due_day)[0]


def enumerate_best(services, start_day, due_day, co2_limit, target):
    """すべての手配を列挙し、条件を満たす最小費用を求める。

    Parameters
    ----------
    services : list of Service
        所要日数の分布が付いたサービス。
    start_day : int
        出荷できる日。
    due_day : int
        納期の日。
    co2_limit : float
        排出量の上限（kg）。
    target : float
        必要な納期遵守確率。

    Returns
    -------
    int or None
        最小費用（円）。手配がなければ None。
    """
    outgoing = defaultdict(list)
    for service in services:
        outgoing[service.from_state].append(service)
    best = None
    stack = [("S", {start_day: 1.0}, 0, 0)]
    while stack:
        state, arrivals, cost, co2 = stack.pop()
        if state == "T":
            on_time = sum(p for day, p in arrivals.items() if day <= due_day)
            if co2 <= co2_limit and on_time >= target - 1e-9:
                best = cost if best is None else min(best, cost)
            continue
        for service in outgoing[state]:
            after = defaultdict(float)
            for ready, p in arrivals.items():
                begin = departure(service, ready)
                for days, probability in service.durations:
                    after[begin + days] += p * probability
            stack.append(
                (service.to_state, after, cost + service.cost_yen, co2 + service.co2_kg)
            )
    return best


def run_scenarios(scenarios):
    """各条件を解き、現行ルール・全列挙・診断と突き合わせる。

    Parameters
    ----------
    scenarios : list of Scenario
        検証する条件。

    Returns
    -------
    list of dict
        条件ごとの結果。response_ms は休止の反映から診断までの時間。

    Raises
    ------
    ValueError
        全列挙または診断と結果が食い違う場合。
    """
    base = read_services()
    result = []
    for case in scenarios:
        began = perf_counter()
        services = available(base, case.closed)
        args = (services, case.start_day, case.due_day, case.co2_limit)
        plan = solve(*args, case.target)
        found = diagnose(*args, case.target)
        ended = perf_counter()

        if (plan is not None) != (found.status == "手配可能"):
            raise ValueError(f"条件{case.id}の診断が求解結果と一致しません")
        if enumerate_best(*args, case.target) != (plan.cost_yen if plan else None):
            raise ValueError(f"条件{case.id}の費用が全列挙と一致しません")
        if plan:
            checked, _ = evaluate(services, plan.ids, case.start_day, case.due_day)
            if abs(checked.on_time - plan.on_time) > 1e-9:
                raise ValueError(f"条件{case.id}の遵守確率が検算と一致しません")
        rule = average_plan(*args)
        result.append(
            {
                "id": case.id,
                "start_day": case.start_day,
                "allowed_days": case.due_day - case.start_day,
                "co2_limit": case.co2_limit,
                "target": case.target,
                "closed": " ".join(case.closed),
                "status": found.status,
                "cost_yen": plan.cost_yen if plan else None,
                "on_time": round(plan.on_time, 4) if plan else None,
                "best_on_time": round(found.best_on_time, 4),
                "extra_days": found.extra_days,
                "extra_co2_kg": found.extra_co2_kg,
                "rule_cost_yen": rule.cost_yen if rule else None,
                "rule_on_time": round(rule.on_time, 4) if rule else None,
                "response_ms": round((ended - began) * 1000, 2),
            }
        )
    return result


def run_grid(dues=range(22, 47), targets=TARGETS):
    """納期と目標の遵守確率を格子状に変え、最小費用を調べる。

    Parameters
    ----------
    dues : iterable of int
        納期の日。
    targets : iterable of float
        目標の遵守確率。

    Returns
    -------
    list of dict
        各組の最小費用。手配できなければ None。
    """
    services = read_services()
    result = []
    for target in targets:
        for due in dues:
            plan = solve(services, 0, due, 8000, target)
            result.append(
                {
                    "due_day": due,
                    "target": target,
                    "cost_yen": plan.cost_yen if plan else None,
                    "on_time": round(plan.on_time, 4) if plan else None,
                }
            )
    return result


def run_co2(limits=(1900, 3000, 8000, 50000), dues=range(22, 47)):
    """排出枠と納期を変え、目標95%での最小費用を調べる。

    Parameters
    ----------
    limits : iterable of int
        排出量の上限（kg）。
    dues : iterable of int
        納期の日。

    Returns
    -------
    list of dict
        各組の最小費用。手配できなければ None。
    """
    services = read_services()
    result = []
    for limit in limits:
        for due in dues:
            plan = solve(services, 0, due, limit)
            result.append(
                {
                    "co2_limit": limit,
                    "due_day": due,
                    "cost_yen": plan.cost_yen if plan else None,
                    "co2_kg": plan.co2_kg if plan else None,
                }
            )
    return result


def stretch(services, factor):
    """最短日数を変えず、そこからの遅れだけを factor 倍（四捨五入）にする。

    Parameters
    ----------
    services : list of Service
        元のサービス。
    factor : float
        遅れに掛ける倍率。0ならばらつきがなくなる。

    Returns
    -------
    list of Service
        ばらつきの大きさを変えたサービス。
    """
    result = []
    for service in services:
        first = service.durations[0][0]
        merged = defaultdict(float)
        for days, p in service.durations:
            merged[first + int((days - first) * factor + 0.5)] += p
        result.append(replace(service, durations=tuple(sorted(merged.items()))))
    return result


def run_spread(factors=(0, 0.5, 1, 1.5, 2, 2.5, 3), targets=(0.8, 0.95, 0.99)):
    """遅れの大きさを変え、最小費用と現行ルールの遵守確率を調べる。

    Parameters
    ----------
    factors : iterable of float
        遅れに掛ける倍率。
    targets : iterable of float
        目標の遵守確率。

    Returns
    -------
    list of dict
        倍率と目標ごとの最小費用。rule_on_time は、元の実績の平均で組んだ
        手配を、遅れの大きさが変わった状況で使った場合の遵守確率。
    """
    base = read_services()
    rule = average_plan(base, 0, 35, 8000)
    result = []
    for factor in factors:
        services = stretch(base, factor)
        actual = evaluate(services, rule.ids, 0, 35)[0].on_time
        for target in targets:
            plan = solve(services, target=target)
            result.append(
                {
                    "factor": factor,
                    "target": target,
                    "cost_yen": plan.cost_yen if plan else None,
                    "rule_on_time": round(actual, 4),
                }
            )
    return result


def _with_durations(services, durations):
    """サービスの所要日数を、IDごとの分布に置き換える。"""
    return [
        replace(s, durations=tuple(sorted(durations[s.id].items()))) for s in services
    ]


def run_records(sizes=(5, 10, 20, 50, 100, 300), targets=(0.95,), trials=40):
    """実績の件数と目標を変え、計画上と本当の遵守確率の差を調べる。

    Parameters
    ----------
    sizes : iterable of int
        サービス一つ当たりの実績件数。
    targets : iterable of float
        求解に渡す目標の遵守確率。
    trials : int
        実績を作り直す回数。

    Returns
    -------
    list of dict
        試行ごとの計画上と本当の遵守確率。本当の値は、実績を作った元の
        分布で計算する。実務では分からない値で、演習だから比較できる。
    """
    base = read_services()
    truth = _with_durations(base, true_distributions())
    result = []
    for size in sizes:
        for trial in range(trials):
            _, history = build(size, 1000 * size + trial)
            counts = defaultdict(lambda: defaultdict(float))
            for row in history:
                counts[row["service_id"]][row["days"]] += 1 / size
            observed = _with_durations(base, counts)
            for target in targets:
                plan = solve(observed, target=target)
                result.append(
                    {
                        "records": size,
                        "target": target,
                        "trial": trial,
                        "cost_yen": plan.cost_yen,
                        "planned": round(plan.on_time, 4),
                        "actual": round(evaluate(truth, plan.ids)[0].on_time, 4),
                    }
                )
    return result


def run_correlation(strengths=(0, 0.2, 0.4, 0.6, 0.8), trials=20000):
    """遅れが同時に起きる傾向を加え、選んだ手配の遵守確率を調べる。

    Parameters
    ----------
    strengths : iterable of float
        各手配に共通する要因の強さ。0なら独立、1なら遅れが完全に連動する。
    trials : int
        試行回数。

    Returns
    -------
    list of dict
        目標と強さごとの遵守確率。各手配の所要日数の分布は変えない。
    """
    services = read_services()
    by_id = {s.id: s for s in services}
    cdf = np.vectorize(NormalDist().cdf)
    rng = np.random.default_rng(SEED)
    result = []
    for target in (0.8, 0.9, 0.95):
        plan = solve(services, target=target)
        shared = rng.standard_normal(trials)
        own = rng.standard_normal((len(plan.ids), trials))
        for strength in strengths:
            now = np.zeros(trials, dtype=int)
            for code, noise in zip(plan.ids, own, strict=True):
                service = by_id[code]
                mixed = np.sqrt(strength) * shared + np.sqrt(1 - strength) * noise
                days = np.array([d for d, _ in service.durations])
                edges = np.cumsum([p for _, p in service.durations])
                edges[-1] = 1
                gap = service.interval_day
                start = now + ((service.first_day - now) % gap if gap else 0)
                now = start + days[np.searchsorted(edges, cdf(mixed))]
            result.append(
                {
                    "target": target,
                    "strength": strength,
                    "planned": round(plan.on_time, 4),
                    "on_time": round(float(np.mean(now <= 35)), 4),
                }
            )
    return result


def scaled_services(sites, units=1, seed=SEED):
    """拠点数と時間の刻みを変えた、計算時間の測定用のサービスを作る。

    Parameters
    ----------
    sites : int
        5工程それぞれの拠点数。隣り合う工程の全拠点を便でつなぐ。
    units : int
        1日を何単位に分けるか。
    seed : int
        乱数の種。

    Returns
    -------
    list of Service
        日数を units 倍した単位で表したサービス。
    """
    rng = random.Random(seed)
    result = []

    def add(origin, target, cost, days, spread, interval):
        weights = [0.6, 0.2, 0.12, 0.08]
        lengths = [days * units + round(k * spread * units) for k in range(4)]
        merged = defaultdict(float)
        for length, weight in zip(lengths, weights, strict=True):
            merged[length + rng.randrange(units)] += weight
        result.append(
            Service(
                f"X{len(result)}",
                origin,
                target,
                "架空",
                cost,
                rng.randint(1, 20) * 100,
                interval * units,
                rng.randrange(interval * units) if interval else 0,
                tuple(sorted(merged.items())),
            )
        )

    previous = ["S"]
    for stage in range(5):
        ready = [f"{stage}-{n}" for n in range(sites)]
        for site in ready:
            for origin in previous:
                add(origin, f"{site}_in", rng.randint(2, 9), 2, 1, 3)
                add(origin, f"{site}_in", rng.randint(9, 16), 1, 0.5, 0)
            add(f"{site}_in", site, rng.randint(5, 15), 3, 1, 0)
            add(f"{site}_in", site, rng.randint(15, 25), 2, 0.5, 0)
        previous = ready
    for origin in previous:
        add(origin, "T", rng.randint(2, 9), 2, 1, 2)
        add(origin, "T", rng.randint(9, 16), 1, 0.5, 0)
    return result


def run_scaling():
    """拠点数と時間の刻みを変え、計算時間と残った候補数を測る。

    Returns
    -------
    list of dict
        条件と乱数の種ごとの、3回測った計算時間の中央値（秒）と候補数。
    """
    cases = [("拠点数", n, n, 1) for n in (2, 3, 4, 6, 8)]
    cases += [("時間の刻み", u, 3, u) for u in (1, 2, 4, 8)]
    result = []
    for kind, value, sites, units in cases:
        for seed in range(3):
            services = scaled_services(sites, units, seed)
            times, stats = [], {}
            for _ in range(3):
                began = perf_counter()
                search(services, 0, 32 * units, 9000, 0.95, stats)
                times.append(perf_counter() - began)
            result.append(
                {
                    "kind": kind,
                    "value": value,
                    "seed": seed,
                    "services": len(services),
                    "labels": stats["labels"],
                    "seconds": round(median(times), 4),
                }
            )
    return result


def save(name, rows):
    """検証結果を output/ に CSV で保存する。

    Parameters
    ----------
    name : str
        ファイル名の識別部分。
    rows : list of dict
        保存する行。
    """
    path = ROOT / f"output/evaluation_{name}.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run():
    """全検証を順に実行し、結果と実行環境を保存する。"""
    solve(read_services())
    for name, action in {
        "scenarios": lambda: run_scenarios(make_scenarios()),
        "grid": run_grid,
        "co2": run_co2,
        "spread": run_spread,
        "records": run_records,
        "margin": lambda: run_records((100,), (0.95, 0.96, 0.97, 0.98, 0.99)),
        "correlation": run_correlation,
        "scaling": run_scaling,
    }.items():
        began = perf_counter()
        save(name, action())
        print(f"{name}: {perf_counter() - began:.1f}秒", flush=True)
    environment = {
        "seed": SEED,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "os": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    run()
