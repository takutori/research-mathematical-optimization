"""条件を変えて、結果・実行不能・計算時間と、「変動は日数の平方根」という仮定を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import numpy as np
import pandas as pd

from .diagnose import diagnose
from .solver import RELAX, ROOT, audit, current_rule, read_data, solve

SEED = 20261228
WORKERS = 8


def scale_stages(data, shelf=1.0, capacity=1.0):
    """棚の費用と容量を、全工程で同じ倍率にする。"""
    stages = {
        i: replace(s, shelf=round(s.shelf * shelf), capacity=s.capacity * capacity)
        for i, s in data.stages.items()
    }
    return replace(data, stages=stages)


def shift_promise(data, days):
    """全製品の納期を、同じ日数だけ動かす。0日より短くはしない。"""
    products = {p: replace(v, promise=max(0, v.promise + days)) for p, v in data.products.items()}
    return replace(data, products=products)


def vary(data, factor, level):
    """一つの条件だけを変えた入力を作る。"""
    if factor == "棚の数の上限":
        return replace(data, max_shelves=level)
    if factor == "棚の費用":
        return scale_stages(data, shelf=level / 100)
    if factor == "棚の容量":
        return scale_stages(data, capacity=level / 100)
    if factor == "納期":
        return shift_promise(data, level)
    if factor == "安全係数":
        return replace(data, z=level)
    days = {k: v + (level if k[1] == "素材調達" else 0) for k, v in data.days.items()}
    return replace(data, days=days)


LEVELS = {
    "棚の数の上限": range(1, 6),
    "棚の費用": (0, 50, 100, 150, 200, 300, 400, 600),
    "棚の容量": (50, 60, 70, 80, 90, 100, 120, 150),
    "納期": range(-3, 9),
    "安全係数": (0.84, 1.04, 1.28, 1.645, 2.05, 2.33),
    "素材調達の日数": (-9, -6, -3, 0, 3, 6, 9),
}


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    data = vary(read_data(), factor, level)
    found = solve(data)
    row = {"factor": factor, "level": level, "status": found.status, "value": found.value}
    if found.value is not None:
        cost = audit(data, found.shelves, found.cover)
        row |= {"shelf": cost["shelf"], "stock": cost["stock"], "shelves": "・".join(found.shelves)}
    return row


def change(data, rng):
    """需要のばらつき、納期、棚、生産日数を、乱数で変える。"""
    products = {
        p: replace(
            v,
            sigma=round(v.sigma * rng.uniform(0.5, 1.8), 1),
            promise=max(0, v.promise + rng.randint(-3, 5)),
        )
        for p, v in data.products.items()
    }
    stages = {
        i: replace(
            s,
            shelf=round(s.shelf * rng.uniform(0.5, 2)),
            capacity=s.capacity * rng.uniform(0.5, 1.4),
        )
        for i, s in data.stages.items()
    }
    days = {
        (p, i): max(1, n + (rng.randint(-5, 7) if i == "素材調達" else rng.randint(-1, 1)))
        for (p, i), n in data.days.items()
    }
    return replace(
        data, products=products, stages=stages, days=days, max_shelves=rng.choice((2, 3, 3, 4))
    )


def condition(number):
    """乱数で変えた一つの条件を解き、今の持ち方と比べ、必要なら原因を調べる。"""
    data = change(read_data(), random.Random(SEED + number))
    started = time.perf_counter()
    found = solve(data)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {
        "scenario": number,
        "max_shelves": data.max_shelves,
        "status": found.status,
        "value": found.value,
        "bound": found.bound,
        "response_seconds": time.perf_counter() - started,
        "rule": audit(data, *current_rule(data))["value"],
    }
    if report:
        for name, need in report.needs.items():
            row[f"need_{name}"] = need[0] if isinstance(need, tuple) else need
        return row | {"causes": " ".join(report.causes)}
    checked = audit(data, found.shelves, found.cover)
    row["shelves"] = "・".join(found.shelves)
    row["audit_ok"] = not checked["problems"] and abs(checked["value"] - found.value) < 1
    row["loose"] = solve(data, sos=False).value
    return row


TROUBLES = {
    "納期がどれも0日になり、棚が1か所だけになる": lambda d: replace(
        shift_promise(d, -99), max_shelves=1
    ),
    "棚が1か所だけになる": lambda d: replace(d, max_shelves=1),
    "棚の容量がどこも半分になる": lambda d: scale_stages(d, capacity=0.5),
    "検査・梱包に置けず、納期がどれも0日になる": lambda d: replace(
        shift_promise(d, -99),
        stages=d.stages | {"検査・梱包": replace(d.stages["検査・梱包"], allowed=False)},
    ),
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


def coverage():
    """備えた日数の間に、需要の変動が zσ√x に収まる割合を、需要の種類ごとに調べる。

    Returns
    -------
    list of dict
        1行が、需要の種類と日数の組。zσ√x は、1日の標準偏差だけから計算する。

    Notes
    -----
    「続く」は、多い日の翌日も多くなりやすい需要（1日ずれの相関0.6）。「まとまる」は、1割の日にだけ、
    まとめて注文が来る需要。どれも、1日の平均は0、標準偏差は1にそろえた。
    """
    rng = np.random.default_rng(SEED)
    count, longest = 100_000, 30
    noise = rng.standard_normal((count, longest))
    lasting = np.empty_like(noise)
    lasting[:, 0] = noise[:, 0]
    for t in range(1, longest):
        lasting[:, t] = 0.6 * lasting[:, t - 1] + 0.8 * noise[:, t]
    # 確率0.1で1、それ以外は0。平均と標準偏差を引いて割る。
    lumps = ((rng.random((count, longest)) < 0.1) - 0.1) / 0.3
    z = read_data().z
    rows = []
    for name, daily in (("正規分布で独立", noise), ("多い日が続く", lasting), ("まとまる", lumps)):
        total = np.cumsum(daily, axis=1)
        for x in (1, 2, 3, 5, 7, 10, 14, 20, 30):
            covered = float((total[:, x - 1] <= z * np.sqrt(x) + 1e-9).mean())
            rows.append({"demand": name, "days": x, "covered": covered})
    return rows


def scaling(item):
    """製品の数を変えて、求解時間を測る。"""
    count, sample = item
    base, rng = read_data(), random.Random(SEED + 100 * count + sample)
    keys = list(base.products)
    data = replace(base, products={}, days={}, holding={})
    for n in range(count):
        p, name = keys[n % len(keys)], f"P{n + 1:02}"
        item = base.products[p]
        data.products[name] = replace(item, sigma=item.sigma * rng.uniform(0.3, 1))
        for i in base.stages:
            data.days[name, i] = base.days[p, i]
            data.holding[name, i] = base.holding[p, i] * rng.uniform(0.7, 1.3)
    data = scale_stages(data, capacity=count / 6)
    found = solve(data)
    return {"products": count, "sample": sample, "status": found.status, "seconds": found.seconds}


def main():
    """すべての検証を行い、結果を output/ に保存する。"""
    started = time.perf_counter()
    # 時間は、他の計算と重ならないように、先に一つずつ測る。
    tables = {"scaling": [scaling((n, k)) for n in (2, 4, 6, 8, 10) for k in range(3)]}
    tables["coverage"] = coverage()
    with ProcessPoolExecutor(WORKERS) as pool:
        jobs = {
            "sweep": pool.map(sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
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
        "relax": list(RELAX),
        "seconds": round(time.perf_counter() - started, 1),
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
