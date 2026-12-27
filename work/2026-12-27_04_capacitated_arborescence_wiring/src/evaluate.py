"""配置、消費電流、供給の条件を変えて、結果・実行不能・計算時間を検証する。"""

import csv
import json
import os
import platform
import random
import sys
import time
from dataclasses import replace

import gurobipy as gp

from .build_data import AISLE_M, DEPTH_M, WIDTH_M, make_devices
from .diagnose import RELAX, diagnose
from .report import current_rule
from .solver import ROOT, audit, build_model, read_data, solve

SEED = 20261227
# 手元の Gurobi は制限版で、変数と制約がそれぞれ2,000までに限られる。
LICENSE_SIZE = 2000


def change(devices, settings, rng):
    """レイアウト変更後の条件を一つ作る。

    Parameters
    ----------
    devices : list of Device
        基本の機器。
    settings : Settings
        基本の条件。
    rng : random.Random
        乱数の生成器。

    Returns
    -------
    tuple of (list of Device, Settings)
        機器ごとに3割の確率で別の場所へ移し、電流を0.8〜1.2倍にする。
        出力口は5〜8口、電圧降下の上限は2.5〜4.0V。
    """
    used = {(d.x_m, d.y_m) for d in devices}
    result = []
    for d in devices:
        if rng.random() < 0.3:
            free = [
                (x, y)
                for x in range(3, WIDTH_M)
                for y in range(1, DEPTH_M)
                if not AISLE_M[0] <= y <= AISLE_M[1] and (x, y) not in used
            ]
            x, y = rng.choice(free)
            used.add((x, y))
            d = replace(d, x_m=x, y_m=y)
        amount = round(d.current_a * rng.uniform(0.8, 1.2), 1)
        result.append(replace(d, current_a=amount))
    ports, drop = rng.randint(5, 8), rng.choice([2.5, 3.0, 3.5, 4.0])
    return result, replace(settings, cabinet_ports=ports, max_drop_v=drop)


def scenarios(devices, settings, count=100):
    """乱数で作った条件ごとに、提案・現行ルール・診断を記録する。"""
    rng = random.Random(SEED)
    result = []
    for number in range(count):
        items, limits = change(devices, settings, rng)
        begin = time.perf_counter()
        found = solve(items, limits)
        note = diagnose(items, limits) if found.status == "実行不能" else None
        seconds = time.perf_counter() - begin
        plan = current_rule(items, limits)
        checked = audit(items, limits, found.parent) if found.parent else None
        row = {
            "scenario": number,
            "total_a": round(sum(d.current_a for d in items), 1),
            "ports": limits.cabinet_ports,
            "max_drop_v": limits.max_drop_v,
            "status": found.status,
            "cost_kyen": found.cost_kyen,
            "bound_kyen": found.bound,
            "audit_ok": not checked["problems"] and not checked["missing"]
            if checked
            else None,
            "rule_missing": len(items) - len(plan),
            "rule_cost_kyen": audit(items, limits, plan)["cost_kyen"],
            "solve_seconds": round(found.seconds, 3),
            "response_seconds": round(seconds, 3),
            "cause": note.cause if note else None,
        }
        for name in RELAX:
            row[f"need_{name}"] = note.need[name].value if note else None
            row[f"status_{name}"] = note.need[name].status if note else None
        row["deferred"] = len(note.deferred) if note and note.deferred else None
        row["deferred_proven"] = note.proven if note else None
        result.append(row)
    return result


def grid(devices, settings):
    """出力口の数と電圧降下の上限を組み合わせて振る。"""
    result = []
    for ports in range(4, 11):
        for drop in (2.0, 2.5, 3.0, 3.5, 4.0):
            found = solve(
                devices,
                replace(settings, cabinet_ports=ports, max_drop_v=drop),
                time_limit_s=60,
            )
            result.append(
                {
                    "ports": ports,
                    "max_drop_v": drop,
                    "status": found.status,
                    "cost_kyen": found.cost_kyen,
                }
            )
    return result


def changes(devices, settings):
    """消費電流、コネクタの定格、通路を越える費用を一つずつ振る。"""
    result = []
    cases = {
        "消費電流の倍率": (0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3),
        "1系統の電流の上限": (8, 10, 12, 14, 16, 20),
        "通路を越える追加費用": (0, 15, 30, 60, 100),
    }
    for name, values in cases.items():
        for value in values:
            items, limits = devices, settings
            if name == "消費電流の倍率":
                items = [
                    replace(d, current_a=round(d.current_a * value, 2)) for d in devices
                ]
            elif name == "1系統の電流の上限":
                limits = replace(settings, max_current_a=value)
            else:
                limits = replace(settings, aisle_extra_kyen=value)
            found = solve(items, limits, time_limit_s=60)
            sides = [settings.cabinet_y_m, *(d.y_m for d in devices)]
            result.append(
                {
                    "change": name,
                    "value": value,
                    "status": found.status,
                    "cost_kyen": found.cost_kyen,
                    "branches": list(found.parent.values()).count(0) or None,
                    "crossings": sum(
                        (sides[i] < settings.aisle_y_m) != (sides[j] < settings.aisle_y_m)
                        for j, i in found.parent.items()
                    )
                    if found.parent
                    else None,
                }
            )
    return result


def margin(devices, settings, count=1000):
    """余裕を見込んで設計した配線が、電流のばらつきに耐える割合を調べる。

    余裕は、設計に使う電流を増やす割合。実際の電流は、機器ごとに独立に
    見積もりの0.8〜1.2倍で、一様に分布するとする。
    """
    rng = random.Random(SEED)
    actual = [
        [replace(d, current_a=d.current_a * rng.uniform(0.8, 1.2)) for d in devices]
        for _ in range(count)
    ]
    result = []
    for ports in (6, 8):
        limits = replace(settings, cabinet_ports=ports)
        for rate in (0, 0.02, 0.04, 0.06, 0.08, 0.1, 0.15):
            planned = [
                replace(d, current_a=round(d.current_a * (1 + rate), 3)) for d in devices
            ]
            found = solve(planned, limits, time_limit_s=60)
            kept = (
                sum(not audit(a, limits, found.parent)["problems"] for a in actual)
                if found.parent
                else None
            )
            result.append(
                {
                    "ports": ports,
                    "margin_percent": round(rate * 100),
                    "status": found.status,
                    "cost_kyen": found.cost_kyen,
                    "kept_percent": None if kept is None else 100 * kept / count,
                }
            )
    return result


def strength(devices, settings, limit_s=10):
    """係数を小さくした式と元の式で、下界と計算時間を比べる。"""
    result = []
    loose = replace(settings, cabinet_ports=8)
    for seed in range(8):
        items = make_devices(20, seed)
        for name, tight in (("元の係数", False), ("小さくした係数", True)):
            model, *_ = build_model(items, loose, tight=tight, linear=True)
            model.optimize()
            relaxed = model.ObjVal if model.Status == gp.GRB.OPTIMAL else None
            found = solve(items, loose, time_limit_s=limit_s, tight=tight)
            result.append(
                {
                    "layout": seed,
                    "formulation": name,
                    "status": found.status,
                    "cost_kyen": found.cost_kyen,
                    "relaxed_kyen": relaxed,
                    "arcs": model.getAttr("NumVars"),
                    "seconds": round(found.seconds, 3),
                }
            )
    return result


def scaling(devices, settings, limit_s=10):
    """機器の数を変え、供給を同じ割合で増やして計算時間を測る。"""
    result = []
    for count in (8, 12, 16, 20, 24, 28, 32):
        for seed in range(6):
            items = make_devices(count, 100 + seed)
            limits = replace(settings, cabinet_ports=count // 4 + 2, max_drop_v=3.5)
            model, *_ = build_model(items, limits)
            model.update()
            row = {
                "devices": count,
                "seed": seed,
                "variables": model.NumVars,
                "constraints": model.NumConstrs,
                "status": "規模超過",
                "cost_kyen": None,
                "bound_kyen": None,
                "seconds": None,
            }
            if max(model.NumVars, model.NumConstrs) <= LICENSE_SIZE:
                found = solve(items, limits, time_limit_s=limit_s)
                row |= {
                    "status": found.status,
                    "cost_kyen": found.cost_kyen,
                    "bound_kyen": found.bound,
                    "seconds": round(found.seconds, 3),
                }
            result.append(row)
    return result


PARTS = {
    f.__name__: f for f in (scenarios, grid, changes, margin, strength, scaling)
}


def main(names):
    """指定した検証を順に実行し、CSV と環境を保存する。

    Parameters
    ----------
    names : list of str
        PARTS の名前。空なら全部を実行する。

    Notes
    -----
    scenarios、strength、scaling は計算時間を測るので、ほかの処理と並行させない。
    """
    devices, settings = read_data()
    for name in names or PARTS:
        begin = time.perf_counter()
        table = PARTS[name](devices, settings)
        path = ROOT / f"output/evaluation_{name}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as target:
            writer = csv.DictWriter(target, table[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
        print(name, len(table), "件", round(time.perf_counter() - begin, 1), "秒")
    info = {
        "python": platform.python_version(),
        "gurobi": ".".join(map(str, gp.gurobi.version())),
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "seed": SEED,
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
