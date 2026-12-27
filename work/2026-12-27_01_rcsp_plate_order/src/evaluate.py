"""条件を変えて繰り返し解き、計算時間・結果・実行不能を検証する。"""

import csv
import json
import os
import platform
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from statistics import median
from time import perf_counter

from .branch_bound import solve_branch_bound
from .build_quotes import STEPS
from .diagnose import diagnose
from .milp import solve_milp
from .solver import ROOT, Quote, read_quotes, schedule, solve

SEED = 20261227


@dataclass(frozen=True)
class Scenario:
    """一回の手配依頼で変わる条件。busy の拠点は作業時間が1.5倍になる。"""

    id: int
    deadline_h: int
    qa_limit: int
    closed: tuple[str, ...]
    busy: tuple[str, ...]


def make_scenarios(count=200, seed=SEED):
    """再現できる乱数で、日々の依頼を模した条件を作る。

    Parameters
    ----------
    count : int
        作る件数。
    seed : int
        乱数の種。

    Returns
    -------
    list of Scenario
        期限28〜80時間、担当枠100〜300分、休止0〜4拠点、混雑0〜6拠点。
        分布は演習用の仮定で、実績ではない。
    """
    rng = random.Random(seed)
    sites = [f"{step[0]}{n}" for step in STEPS for n in range(1, 5)]
    result = []
    for index in range(1, count + 1):
        picked = rng.sample(sites, 10)
        closed = rng.randint(0, 4)
        result.append(
            Scenario(
                index,
                rng.randint(28, 80),
                rng.randrange(100, 301, 5),
                tuple(sorted(picked[:closed])),
                tuple(sorted(picked[4 : 4 + rng.randint(0, 6)])),
            )
        )
    return result


def apply_scenario(quotes, scenario):
    """休止拠点への搬送を除き、混雑拠点の作業時間を切り上げで1.5倍にする。

    Parameters
    ----------
    quotes : list of Quote
        基本の見積。
    scenario : Scenario
        今回の条件。

    Returns
    -------
    list of Quote
        条件を反映した見積。
    """
    closed = {f"{site}_in" for site in scenario.closed}
    return [
        replace(q, elapsed_h=(3 * q.elapsed_h + 1) // 2)
        if q.to_state in scenario.busy
        else q
        for q in quotes
        if q.to_state not in closed
    ]


def rule_plan(quotes):
    """現行ルールの手配。番号の小さい拠点を選び、すべて特急にする。

    Parameters
    ----------
    quotes : list of Quote
        条件を反映した見積。

    Returns
    -------
    tuple of str or None
        見積 ID 列。進める先がなくなれば None。
    """
    state, ids = "S", []
    while state != "T":
        options = [
            q
            for q in quotes
            if q.from_state == state
            and any(word in q.operation for word in ("専用", "優先", "臨時"))
        ]
        if not options:
            return None
        edge = min(options, key=lambda q: q.to_state)
        ids.append(edge.id)
        state = edge.to_state
    return tuple(ids)


def run_scenarios(scenarios):
    """各条件を解き、現行ルール・実行不能の診断と突き合わせる。

    Parameters
    ----------
    scenarios : list of Scenario
        検証する条件。

    Returns
    -------
    list of dict
        条件ごとの結果。response_ms は条件の反映から診断、日程作成まで、
        solve_ms はそのうち最安案の計算だけの時間。

    Raises
    ------
    ValueError
        最安案が制約を破る、または診断と食い違う場合。
    """
    base = read_quotes()
    result = []
    for case in scenarios:
        began = perf_counter()
        quotes = apply_scenario(base, case)
        solving = perf_counter()
        plan, _ = solve(quotes, case.deadline_h, case.qa_limit)
        solved = perf_counter()
        found = diagnose(quotes, case.deadline_h, case.qa_limit)
        last = schedule(quotes, plan.ids)[-1] if plan else None
        ended = perf_counter()

        if (plan is not None) != (found.status == "手配可能"):
            raise ValueError(f"条件{case.id}の診断が求解結果と一致しません")
        if plan and (
            last["end_h"] > case.deadline_h or last["cumulative_qa_min"] > case.qa_limit
        ):
            raise ValueError(f"条件{case.id}の最安案が制約を破っています")

        ids = rule_plan(quotes)
        rows = schedule(quotes, ids) if ids else []
        rule_ok = bool(rows) and (
            rows[-1]["end_h"] <= case.deadline_h
            and rows[-1]["cumulative_qa_min"] <= case.qa_limit
        )
        result.append(
            {
                "id": case.id,
                "deadline_h": case.deadline_h,
                "qa_limit": case.qa_limit,
                "closed": " ".join(case.closed),
                "busy": " ".join(case.busy),
                "status": found.status,
                "cost_yen": plan.cost_yen if plan else None,
                "extra_h": found.extra_h,
                "extra_qa_min": found.extra_qa_min,
                "rule_ok": rule_ok,
                "rule_cost_yen": sum(r["cost_yen"] for r in rows) if rule_ok else None,
                "solve_ms": round((solved - solving) * 1000, 2),
                "response_ms": round((ended - began) * 1000, 2),
            }
        )
    return result


def verify(case):
    """一つの条件を二つの別解法でも解き、費用を照合する。

    Parameters
    ----------
    case : Scenario
        照合する条件。

    Returns
    -------
    dict
        各解法の費用と判定。混合整数計画は時間がかかるため条件60までとし、
        制限時間10秒で証明できなければ「未確定」とする。
    """
    quotes = apply_scenario(read_quotes(), case)
    plan, _ = solve(quotes, case.deadline_h, case.qa_limit)
    cost = plan.cost_yen if plan else None
    other = solve_branch_bound(quotes, case.deadline_h, case.qa_limit)
    status, milp_cost = "対象外", None
    if case.id <= 60:
        status, milp_cost = solve_milp(quotes, case.deadline_h, case.qa_limit)
    agreed = cost == other and (status in ("対象外", "未確定") or cost == milp_cost)
    return {
        "id": case.id,
        "cost_yen": cost,
        "branch_bound_yen": other,
        "milp_status": status,
        "milp_cost_yen": milp_cost,
        "match": "一致" if agreed else "不一致",
    }


def run_grid(deadlines=range(28, 73, 2), limits=range(120, 301, 15)):
    """期限と担当枠を格子状に変え、最小費用を調べる。

    Parameters
    ----------
    deadlines : iterable of int
        期限（時間）。
    limits : iterable of int
        品質担当の上限（分）。

    Returns
    -------
    list of dict
        各組の最小費用。手配できなければ cost_yen は None。
    """
    quotes = read_quotes()
    result = []
    for limit in limits:
        for deadline in deadlines:
            plan, _ = solve(quotes, deadline, limit)
            result.append(
                {
                    "deadline_h": deadline,
                    "qa_limit": limit,
                    "cost_yen": plan.cost_yen if plan else None,
                }
            )
    return result


def run_sites():
    """基本条件から拠点を一つずつ休止・混雑させ、最安案の変化を調べる。

    Returns
    -------
    list of dict
        拠点と変化ごとの最小費用、基本条件からの増額、引渡し時刻、担当分数。
        手配できなければ、これらは None。
    """
    base = read_quotes()
    before = solve(base)[0].cost_yen
    result = []
    for code, task, *_ in STEPS:
        for number in range(1, 5):
            site = f"{code}{number}"
            for change in ("休止", "混雑"):
                closed, busy = ((site,), ()) if change == "休止" else ((), (site,))
                case = Scenario(0, 64, 240, closed, busy)
                quotes = apply_scenario(base, case)
                plan, _ = solve(quotes, case.deadline_h, case.qa_limit)
                last = schedule(quotes, plan.ids)[-1] if plan else {}
                result.append(
                    {
                        "site": site,
                        "task": task,
                        "change": change,
                        "cost_yen": plan.cost_yen if plan else None,
                        "extra_yen": plan.cost_yen - before if plan else None,
                        "end_h": last.get("end_h"),
                        "qa_min": last.get("cumulative_qa_min"),
                    }
                )
    return result


def run_site_counts(counts=range(0, 13, 2), draws=30):
    """同時に休止・混雑する拠点数を増やし、費用と手配の可否を調べる。

    Parameters
    ----------
    counts : iterable of int
        休止または混雑する拠点数。
    draws : int
        拠点の選び方を乱数で変える回数。

    Returns
    -------
    list of dict
        変化と拠点数ごとの、手配できた割合と最小費用の中央値・最小・最大。
        期限64時間、担当枠240分で、費用は手配できた場合だけで集計する。
    """
    base = read_quotes()
    sites = [f"{step[0]}{n}" for step in STEPS for n in range(1, 5)]
    result = []
    for change in ("休止", "混雑"):
        rng = random.Random(SEED)
        for count in counts:
            costs = []
            for _ in range(draws):
                picked = tuple(rng.sample(sites, count))
                closed, busy = (picked, ()) if change == "休止" else ((), picked)
                case = Scenario(0, 64, 240, closed, busy)
                plan, _ = solve(apply_scenario(base, case), 64, 240)
                if plan:
                    costs.append(plan.cost_yen)
            result.append(
                {
                    "change": change,
                    "count": count,
                    "draws": draws,
                    "feasible_rate": len(costs) / draws,
                    "median_yen": median(costs) if costs else None,
                    "min_yen": min(costs, default=None),
                    "max_yen": max(costs, default=None),
                }
            )
    return result


def scaled_quotes(sites, units_per_hour=1, seed=SEED):
    """拠点数と時間の刻みを変えた、計算時間の測定用の見積を作る。

    Parameters
    ----------
    sites : int
        各工程の拠点数。隣り合う工程の全拠点を便でつなぐ。
    units_per_hour : int
        1時間を何単位に分けるか。12なら5分刻み。
    seed : int
        乱数の種。

    Returns
    -------
    list of Quote
        elapsed_h と interval_h を指定した刻みの単位で表した見積。
    """
    rng = random.Random(seed)
    result = []

    def add(origin, target, name, cost, hours, minutes, interval):
        elapsed = hours * units_per_hour + rng.randrange(units_per_hour)
        result.append(
            Quote(
                f"X{len(result)}",
                origin,
                target,
                name,
                cost * 1000,
                elapsed,
                minutes,
                interval * units_per_hour,
            )
        )

    previous = ["S"]
    for code, task, price, hours, minutes in STEPS:
        ready = [f"{code}{n}" for n in range(sites)]
        for site in ready:
            for origin in previous:
                add(
                    origin,
                    site + "_in",
                    "定期便",
                    rng.randint(1, 3),
                    rng.randint(2, 4),
                    5,
                    8,
                )
                add(
                    origin,
                    site + "_in",
                    "専用便",
                    rng.randint(5, 9),
                    rng.randint(1, 3),
                    5,
                    0,
                )
            fee = price + rng.randint(0, 3)
            work = max(1, hours + rng.randint(-1, 2))
            qa = minutes - 5 * rng.randint(0, 2)
            add(site + "_in", site, task, fee, work, qa, 0)
            add(
                site + "_in",
                site,
                task + "優先",
                fee + 5,
                max(1, work // 2),
                max(5, qa // 2),
                0,
            )
        previous = ready
    for origin in previous:
        add(origin, "T", "定期集荷", 2, 1, 5, 8)
        add(origin, "T", "臨時集荷", 6, 1, 5, 0)
    return result


def run_scaling():
    """問題の規模を変え、二つの解法の計算時間を測る。

    Returns
    -------
    list of dict
        拠点数または時間の刻み、解法、乱数の種ごとの計算時間（秒）。
        動的計画法は3回の中央値、混合整数計画は1回の値で上限10秒。
    """
    cases = [("拠点数", n, n, 1) for n in (2, 3, 4, 6, 8, 12, 16)]
    cases += [("時間の刻み", u, 4, u) for u in (1, 2, 4, 12)]
    result = []
    for kind, value, sites, units in cases:
        for seed in range(3):
            quotes = scaled_quotes(sites, units, seed)
            times = []
            for _ in range(3):
                began = perf_counter()
                plan, _ = solve(quotes, 64 * units, 240)
                times.append(perf_counter() - began)
            row = {"kind": kind, "value": value, "seed": seed, "edges": len(quotes)}
            result.append(
                {
                    **row,
                    "method": "動的計画法",
                    "status": "最適" if plan else "実行不能",
                    "seconds": round(median(times), 4),
                }
            )
            if kind == "拠点数" and sites <= 4:
                began = perf_counter()
                status, cost = solve_milp(quotes)
                seconds = perf_counter() - began
                if status != "未確定" and cost != (plan.cost_yen if plan else None):
                    raise ValueError(f"規模{sites}、種{seed}で二つの解法が一致しません")
                result.append(
                    {
                        **row,
                        "method": "混合整数計画",
                        "status": status,
                        "seconds": round(seconds, 4),
                    }
                )
    return result


def run_delay(targets=range(64, 30, -2), rates=(0.05, 0.15), trials=5000):
    """目標期限を早めて余裕を持たせた案の、納期遵守率を調べる。

    Parameters
    ----------
    targets : iterable of int
        計画時に使う期限（時間）。
    rates : iterable of float
        各手配が2時間遅れる確率。手配ごとに独立とする演習用の仮定。
    trials : int
        試行回数。

    Returns
    -------
    list of dict
        案ごとの費用と、本来の期限64時間を守れた割合。遅れても見積の順序は
        変えず、間に合わなかった定期便は次の便に乗る。
    """
    quotes = read_quotes()
    by_id = {q.id: q for q in quotes}
    plans = {}
    for target in targets:
        plan, _ = solve(quotes, target)
        if plan:
            plans.setdefault(plan.ids, (target, plan.cost_yen))
    result = []
    for rate in rates:
        rng = random.Random(SEED)
        draws = [[2 * (rng.random() < rate) for _ in range(13)] for _ in range(trials)]
        for ids, (target, cost) in plans.items():
            steps = [(by_id[i].interval_h, by_id[i].elapsed_h) for i in ids]
            hits = 0
            for delays in draws:
                time = 0
                for (interval, elapsed), delay in zip(steps, delays, strict=True):
                    time += ((-time) % interval if interval else 0) + elapsed + delay
                hits += time <= 64
            result.append(
                {
                    "target_h": target,
                    "planned_end_h": schedule(quotes, ids)[-1]["end_h"],
                    "cost_yen": cost,
                    "delay_rate": rate,
                    "on_time_rate": hits / trials,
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
        writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run():
    """全検証を順に実行し、結果と実行環境を保存する。

    Returns
    -------
    dict
        検証名ごとの結果。
    """
    quotes = read_quotes()
    solve(quotes)
    scenarios = make_scenarios()
    # 時間を測らない照合だけを並列にし、終わってから計算時間を測る。
    with ProcessPoolExecutor(max_workers=8) as pool:
        verified = list(pool.map(verify, scenarios))
    if any(row["match"] == "不一致" for row in verified):
        raise ValueError("別解法と費用が一致しません")
    results = {
        "scenarios": run_scenarios(scenarios),
        "verification": verified,
        "grid": run_grid(),
        "sites": run_sites(),
        "site_counts": run_site_counts(),
        "scaling": run_scaling(),
        "delay": run_delay(),
    }
    for name, rows in results.items():
        save(name, rows)
    environment = {
        "seed": SEED,
        "python": platform.python_version(),
        "os": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return results


if __name__ == "__main__":
    run()
