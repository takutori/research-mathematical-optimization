"""条件を変えて、結果・洗浄時間のずれ・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .build_data import COLORS, LAST, SPECIAL, wash_table
from .diagnose import diagnose
from .solver import ROOT, Color, Data, audit, bound, by_rule, solve

SEED = 20261228
WORKERS = 6


def build(last=LAST, colors=COLORS, **options):
    """色の一覧から、洗浄時間の表を作り直した入力を返す。"""
    return Data(last, tuple(colors), wash_table(last, colors, **options), SPECIAL)


def random_color(rng, name):
    """色味、明るさ、メタリックかどうかを、乱数で決めた色を作る。"""
    metallic = rng.random() < 0.25
    light = rng.randint(25, 80) if metallic else rng.randint(5, 98)
    hue = rng.choice(("無彩", "赤", "黄", "緑", "青"))
    return Color(name, hue, light, metallic, rng.choice((10, 15, 20, 30)))


def random_day(rng, count):
    """乱数で作った色の、1日の入力を返す。"""
    colors = [random_color(rng, f"色{k + 1}") for k in range(count)]
    return build(random_color(rng, "前日の色"), colors)


def compare(data, found):
    """求めた結果を、モデルを使わない検算と、今のやり方に並べる。"""
    row = {"status": found.status, "value": found.value, "cuts": found.cuts}
    if found.order:
        value, _, problems = audit(data, found.order)
        row["audit_ok"] = not problems and value == found.value
    order = by_rule(data)
    row["rule_value"] = audit(data, order)[0] if order else None
    return row


SWEEP = {
    "明るい色へ戻る洗浄": ((0, 50, 100, 150, 200, 300), lambda v: build(lighten=v / 100)),
    "メタリックの後の洗浄": ((0, 50, 100, 150, 200, 300), lambda v: build(metal=v / 100)),
    "メタリックの後に塗れない明るさ": (
        (100, 90, 80, 70, 60, 50, 40, 30),
        lambda v: build(limit=v),
    ),
    "前日の最後の色": (
        tuple(range(len(COLORS))),
        lambda v: build(COLORS[v], [LAST_TODAY, *(c for c in COLORS if c is not COLORS[v])]),
    ),
}
LAST_TODAY = replace(LAST, minutes=15)


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    data = SWEEP[factor][1](level)
    found = solve(data)
    label = COLORS[level].name if factor == "前日の最後の色" else level
    names = " ".join(data.name(i) for i in found.order)
    return {"factor": factor, "level": label, "order": names} | compare(data, found)


def condition(number):
    """乱数で作った1日（12〜24色）を解き、必要なら原因を調べる。"""
    rng = random.Random(SEED + number)
    data = random_day(rng, rng.randint(12, 24))
    started = time.perf_counter()
    found = solve(data)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "colors": len(data.colors)}
    row |= {"response_seconds": time.perf_counter() - started} | compare(data, found)
    if report:
        row["causes"] = " ".join(report.causes)
    return row


def missing(item):
    """塗れない組を乱数で増やし、1本に並べられるかと、必要な対応を調べる。"""
    share, sample = item
    data, rng = build(), random.Random(SEED + 100 * share + sample)
    wash = tuple(
        tuple(None if j and i != j and rng.random() < share / 100 else v for j, v in enumerate(row))
        for i, row in enumerate(data.wash)
    )
    data = replace(data, wash=wash)
    started = time.perf_counter()
    found = solve(data)
    row = {"share": share, "sample": sample, "status": found.status, "value": found.value}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {f"need_{k}": v.amount for k, v in report.needs.items()}
        row["causes"] = " ".join(report.causes)
    return row | {"response_seconds": time.perf_counter() - started}


def drift(width):
    """実際の洗浄時間が、切り替えごとに ±width% ずれたときの、順番の良さを調べる。

    regret は、決めた順をそのまま使ったときと、実際の時間を知って決め直したときの差（分）。
    """
    data, rng = build(), random.Random(SEED + width)
    plans = {"提案": solve(data).order, "今のやり方": by_rule(data)}
    count, total = 100, dict.fromkeys(plans, 0)
    worse = 0
    for _ in range(count):
        wash = tuple(
            tuple(
                None if v is None else round(v * rng.uniform(1 - width / 100, 1 + width / 100), 2)
                for v in row
            )
            for row in data.wash
        )
        real = replace(data, wash=wash)
        best = audit(real, solve(real).order)[0]
        spent = {name: audit(real, order)[0] for name, order in plans.items()}
        for name in plans:
            total[name] += spent[name] - best
        worse += spent["提案"] > spent["今のやり方"]
    row = {"width": width, "worse_than_rule": worse / count}
    return row | {f"regret_{name}": v / count for name, v in total.items()}


def paler(limit, last, names):
    """前日の色と今日の色を選び直し、メタリックの後に塗れない明るさを変えた入力を返す。"""
    table = {v.name: v for v in COLORS}
    return build(table[last], [table[n] for n in names], limit=limit)


TROUBLES = {
    "前日がシルバーで、今日は淡い色とメタリックだけ": lambda: paler(
        70, "シルバー", ("白", "アイボリー", "クリーム", "薄グレー", "ガンメタ", "青メタ")
    ),
    "メタリックの後に、明るさ20以上を塗れなくなる": lambda: paler(
        20, "ガンメタ", ("白", "黄", "赤", "青", "緑", "シルバー", "赤メタ")
    ),
    "白だけが、どの色の後にも塗れない": lambda: replace(
        build(),
        wash=tuple((r[0], None if i != 1 else r[1], *r[2:]) for i, r in enumerate(build().wash)),
    ),
}


def trouble(name):
    """並べられなくなりそうな条件を診断する。"""
    data = TROUBLES[name]()
    found = solve(data)
    row = {"case": name, "status": found.status, "value": found.value}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {f"need_{k}": v.amount for k, v in report.needs.items()}
        row["message"] = report.message()
    return row


def scaling(item):
    """色の数を変えて、二つの定式化の求解時間と、整数の条件を外した値を測る。"""
    count, sample = item
    data = random_day(random.Random(SEED + 1000 * count + sample), count)
    cut, potential = solve(data), solve(data, potential=True, limit_s=10)
    row = {"colors": count, "sample": sample, "status": cut.status, "value": cut.value}
    row |= {"cuts": cut.cuts, "seconds": cut.seconds}
    row |= {"potential_status": potential.status, "potential_seconds": potential.seconds}
    for name in ("割当", "ポテンシャル", "部分巡回路除去"):
        row[f"bound_{name}"] = bound(data, name)
    return row


JOBS = {
    "scaling": (scaling, [(n, k) for n in (10, 20, 30, 40) for k in range(5)]),
    "sweep": (sweep, [(f, v) for f, (levels, _) in SWEEP.items() for v in levels]),
    "drift": (drift, (0, 10, 20, 30, 50)),
    "missing": (missing, [(s, k) for s in (0, 30, 50, 60, 70, 80, 85, 90) for k in range(20)]),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(100)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    for name in sys.argv[1:] or JOBS:
        work, items = JOBS[name]
        if name in ("scaling", "trouble"):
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
