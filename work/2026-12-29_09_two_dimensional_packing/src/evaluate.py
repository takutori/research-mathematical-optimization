"""条件を変えて、使う奥行き・載りきらない原因・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import prod

import gurobipy
import pandas as pd

from .diagnose import diagnose
from .solver import (
    DEPTH,
    ROOT,
    Box,
    Data,
    area_bound,
    audit,
    by_hand,
    length_of,
    read_data,
    read_stack,
    solve,
    support,
)

SEED = 20261229
WORKERS = 4


def turning(data, choice):
    """荷物を回してよいかを、全部そろえて変える。"""
    if choice == "今のまま":
        return data
    return replace(data, boxes=tuple(replace(b, turn=choice == "全部回せる") for b in data.boxes))


CHANGES = {
    "隙間": lambda d, v: replace(d, gap=v),
    "荷台の幅": lambda d, v: replace(d, bed=(v, d.bed[DEPTH])),
    "回してよいか": turning,
}
LEVELS = {
    "隙間": (0, 2, 5, 8, 10, 15, 20),
    "荷台の幅": (200, 210, 220, 230, 237, 245, 255, 265),
    "回してよいか": ("全部回せない", "今のまま", "全部回せる"),
}


def outcome(data, limit_s=20):
    """解いた結果に、検算、面積の下界、今のやり方を並べる。"""
    found, hand = solve(data, limit_s=limit_s), by_hand(data)
    row = {"status": found.status, "length": found.length, "bound": found.bound}
    row |= {"area": area_bound(data), "hand": length_of(hand) if hand else None}
    row |= {"seconds": found.seconds, "nodes": found.nodes}
    if found.places:
        row["audit_ok"] = not audit(data, found.places) and not audit(data, hand)
    return row


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    return {"factor": factor, "level": level} | outcome(CHANGES[factor](read_data(), level))


def random_boxes(rng, count, more=0):
    """5cm刻みの大きさの荷物を、乱数で作る。5個に1個は回せない。

    幅は40〜150cm、奥行きは60〜180cm。more（cm）を足すと、その分だけ大きい荷物になる。
    """
    return tuple(
        Box(
            f"荷物{k + 1}",
            (more + rng.randrange(40, 151, 5), more + rng.randrange(60, 181, 5)),
            rng.random() < 0.8,
        )
        for k in range(count)
    )


def condition(number):
    """乱数で作った便を解き、載りきらなければ原因を調べる。"""
    rng = random.Random(SEED + number)
    data = replace(read_data(), boxes=random_boxes(rng, rng.randint(8, 10), 15))
    row = {"scenario": number, "boxes": len(data.boxes)}
    started = time.perf_counter()
    report = diagnose(data)
    row["response_seconds"] = time.perf_counter() - started
    row |= {"judge": report.status, "causes": " / ".join(report.causes)} | outcome(data, 10)
    if report.later:
        row |= {"left": len(report.left), "left_status": report.later.status}
        row["left_ok"] = not audit(data, report.later.places, report.later.left, data.bed[DEPTH])
        row["turning"] = report.turning
    return row


TROUBLES = {
    "荷台の奥行きが600cm（ちょうど）": lambda d: replace(d, bed=(237, 600)),
    "荷台の奥行きが590cm": lambda d: replace(d, bed=(237, 590)),
    "荷台の奥行きが610cmで、全部回せない": lambda d: turning(
        replace(d, bed=(237, 610)), "全部回せない"
    ),
    "隙間を15cmにする": lambda d: replace(d, gap=15),
    "木箱Aがもう1つ増える": lambda d: replace(
        d, boxes=(*d.boxes, replace(d.boxes[1], name="木箱A2"))
    ),
    "幅240cmの板が増える": lambda d: replace(d, boxes=(*d.boxes, Box("板", (240, 20), False))),
}


def trouble(name):
    """載りきらなくなりそうな条件を診断する。"""
    report = diagnose(TROUBLES[name](read_data()))
    row = {"case": name, "status": report.status, "causes": " / ".join(report.causes)}
    if report.longer:
        row |= {"longer_low": report.longer[0], "longer_high": report.longer[1]}
    if report.later:
        row |= {"left": " ".join(report.left), "left_status": report.later.status}
        row["turning"] = report.turning
    return row


def scaling(item):
    """荷物の数を変え、強い式の有無と Big M の大きさによる、求解時間の違いを測る。"""
    count, sample = item
    rng = random.Random(SEED + 1000 * count + sample)
    data = replace(read_data(), boxes=random_boxes(rng, count))
    row = {"boxes": count, "sample": sample}
    ways = {"strong": {}}
    if count <= 10:
        ways |= {"weak": {"strong": False}, "loose": {"strong": False, "big_m": 10}}
    for name, options in ways.items():
        found = solve(data, limit_s=10, **options)
        row |= {f"{name}_status": found.status, f"{name}_seconds": found.seconds}
        row |= {f"{name}_length": found.length, f"{name}_bound": found.bound}
        row[f"{name}_nodes"] = found.nodes
    return row


def stacking(item):
    """3次元の小さな例で、天井の高さか、箱の数を変える。"""
    factor, level = item
    data = read_stack()
    if factor == "高さ":
        data = replace(data, bed=(*data.bed[:2], level))
    else:
        rng = random.Random(SEED + level)
        boxes = tuple(
            Box(
                f"箱{k + 1}",
                (
                    rng.randrange(70, 131, 10),
                    rng.randrange(90, 161, 10),
                    rng.randrange(80, 141, 10),
                ),
            )
            for k in range(level)
        )
        data = replace(data, boxes=boxes)
    found = solve(data, limit_s=20, settle=True)
    row = {"factor": factor, "level": level, "status": found.status, "length": found.length}
    if not found.places:
        return row
    row |= {"bound": found.bound, "volume": area_bound(data), "seconds": found.seconds}
    row |= {"nodes": found.nodes, "least_support": min(support(found.places).values())}
    flat = Data(tuple(Box(b.name, b.size[:2], b.turn) for b in data.boxes), data.bed[:2])
    row["flat_length"] = solve(flat, limit_s=20).length
    row["filled"] = sum(prod(b.size) for b in data.boxes) / (
        data.bed[0] * found.length * data.bed[2]
    )
    return row | {"audit_ok": not audit(data, found.places)}


JOBS = {
    "scaling": (scaling, [(n, k) for n in (6, 8, 10, 12) for k in range(3)]),
    "stacking": (
        stacking,
        [("高さ", v) for v in (120, 160, 200, 230, 260, 300)]
        + [("数", n) for n in (4, 5, 6, 7, 8)],
    ),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(60)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    for name in sys.argv[1:] or list(JOBS):
        work, items = JOBS[name]
        if name in ("scaling", "stacking"):
            # 時間は、この検証の中の他の計算と重ならないように、一つずつ測る。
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
        "note": "別の計算が同時に動いていた可能性がある",
    }
    (ROOT / "output/evaluation_environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
