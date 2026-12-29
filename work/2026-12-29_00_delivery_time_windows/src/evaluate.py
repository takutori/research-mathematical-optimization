"""条件を変えて、結果・遅れ・実行不能・計算時間を検証する。"""

import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import gurobipy
import pandas as pd

from .build_data import travel_table
from .diagnose import diagnose
from .solver import (
    RELAX,
    ROOT,
    ROUTE_LIMIT,
    Store,
    audit,
    by_hand,
    list_routes,
    read_data,
    solve,
    timeline,
)

SEED = 20261229
WORKERS = 6


def each(data, change):
    """店を一つずつ change で作り直す。"""
    return replace(data, stores=tuple(change(s) for s in data.stores))


def no_window(data):
    """時間帯の約束をなくす。"""
    return each(data, lambda s: replace(s, early=data.start, late=data.end))


def no_work_limit(data):
    """1台ごとの勤務時間の上限をなくす。"""
    return replace(data, work_limit=data.end - data.start)


def one_depot(data, d):
    """車庫 d だけを残し、全部のトラックをそこに置く。"""
    keep = [d, *data.store_ids]
    depot = replace(data.depots[d], trucks=sum(v.trucks for v in data.depots))
    travel = tuple(tuple(data.travel[i][j] for j in keep) for i in keep)
    return replace(data, depots=(depot,), travel=travel)


def widen(data, minutes):
    """約束の時間帯を、前後に minutes 分ずつ広げる。負なら縮め、逆転したら真ん中にそろえる。"""

    def change(s):
        middle = (s.early + s.late) // 2
        return replace(s, early=min(s.early - minutes, middle), late=max(s.late + minutes, middle))

    return each(data, change)


def slower(data, percent):
    """移動時間を percent % にする。1分単位に切り上げる。"""
    table = tuple(tuple(-(-n * percent // 100) for n in row) for row in data.travel)
    return replace(data, travel=table)


def longer(data, percent):
    """荷降ろしの時間を percent % にする。1分単位に切り上げる。"""
    return each(data, lambda s: replace(s, minutes=-(-s.minutes * percent // 100)))


STAGES = {
    "容量だけ": lambda d: no_window(no_work_limit(d)),
    "＋時間枠": no_work_limit,
    "＋勤務時間": lambda d: d,
}
CHANGES = {
    "積載量": lambda d, v: replace(d, capacity=v),
    "車庫ごとの台数": lambda d, v: replace(d, depots=tuple(replace(p, trucks=v) for p in d.depots)),
    "約束の幅": widen,
    "移動時間": slower,
    "勤務時間": lambda d, v: replace(d, work_limit=v),
    "店の数の上限": lambda d, v: replace(d, max_stops=v),
}
LEVELS = {
    "積載量": (8, 9, 10, 11, 12, 13, 14),
    "車庫ごとの台数": (1, 2, 3, 4, 5),
    "約束の幅": (-45, -30, -15, 0, 15, 30, 45),
    "移動時間": (50, 75, 100, 125, 150, 175, 200),
    "勤務時間": (120, 150, 180, 210, 240, 270, 300),
    "店の数の上限": (1, 2, 3, 4, 5),
}


def compare(data, found):
    """求めた結果を、モデルを使わない検算と、今のやり方に並べる。"""
    row = {"status": found.status, "routes": found.candidates, "cost": found.cost}
    if found.routes:
        cost, problems = audit(data, found.routes)
        row |= {"trucks": len(found.routes), "bound": found.bound}
        row["audit_ok"] = not problems and cost == found.cost
    hand = by_hand(data)
    if hand:
        row |= {"hand_cost": sum(v.cost for v in hand), "hand_trucks": len(hand)}
    return row


def attempt(data):
    """解く。ルートが多すぎるときは、その本数を付けて「上限超え」とする。"""
    routes = list_routes(data)
    if len(routes) + len(data.depots) > ROUTE_LIMIT:
        return {"status": "上限超え", "routes": len(routes)}
    return compare(data, solve(data, routes=routes))


def stage(item):
    """条件を一つずつ足して解く。"""
    place, name = item
    data = STAGES[name](read_data())
    if place != "車庫2つ":
        data = one_depot(data, ("北だけ", "南だけ").index(place))
    return {"depots": place, "stage": name} | attempt(data)


def sweep(item):
    """一つの条件だけを変えて解く。"""
    factor, level = item
    return {"factor": factor, "level": level} | attempt(CHANGES[factor](read_data(), level))


def random_day(rng, count, trucks=(2, 3, 4)):
    """基本条件と同じ広さの町で、車庫、店の位置、需要、時間帯を乱数で作る。"""
    base = read_data()
    depots = tuple(replace(d, trucks=rng.choice(trucks)) for d in base.depots)
    stores = []
    for k in range(count):
        spot = (round(rng.uniform(1, 29), 1), round(rng.uniform(1, 21), 1))
        demand, early = rng.randint(3, 5), rng.randrange(270, 481, 30)
        late = early + rng.choice((30, 60, 90))
        stores.append(Store(f"店{k + 1}", *spot, demand, 10 + 5 * (demand - 1), early, late))
    table = travel_table([(p.x, p.y) for p in (*depots, *stores)])
    return replace(base, depots=depots, stores=tuple(stores), travel=table)


def condition(number):
    """乱数で作った1日を解き、必要なら原因を調べる。"""
    data = random_day(random.Random(SEED + number), 16)
    started = time.perf_counter()
    routes = list_routes(data)
    if len(routes) + len(data.depots) > ROUTE_LIMIT:
        return {"scenario": number, "status": "上限超え", "routes": len(routes)}
    found = solve(data, routes=routes)
    report = diagnose(data) if found.status == "実行不能" else None
    row = {"scenario": number, "response_seconds": time.perf_counter() - started}
    row |= {"supply": sum(d.trucks for d in data.depots)} | compare(data, found)
    if report:
        row |= {f"need_{k}": "不可" if v is None else v for k, v in report.needs.items()}
        row["causes"] = " ".join(report.causes)
    return row


def delay(width):
    """移動と荷降ろしの時間が1件ごとに ±width% ずれたとき、約束に遅れる割合を調べる。

    「1割の余裕」は、移動と荷降ろしを1割長く見積もって作った計画。順番と出発の時刻は変えない。
    """
    data, rng = read_data(), random.Random(SEED)
    plans = {
        "提案": solve(data).routes,
        "1割の余裕": solve(slower(longer(data, 110), 110)).routes,
        "今のやり方": by_hand(data),
    }
    count, size = 1000, len(data.travel)
    late, stores = dict.fromkeys(plans, 0), dict.fromkeys(plans, 0)
    for _ in range(count):
        rate = [
            [rng.uniform(1 - width / 100, 1 + width / 100) for _ in range(size)]
            for _ in range(size)
        ]
        real = replace(
            data,
            travel=tuple(
                tuple(n * r for n, r in zip(a, b, strict=True))
                for a, b in zip(data.travel, rate, strict=True)
            ),
            stores=tuple(
                replace(s, minutes=s.minutes * rate[i][i])
                for i, s in zip(data.store_ids, data.stores, strict=True)
            ),
        )
        for name, routes in plans.items():
            wrong = [
                p
                for v in routes
                for p in timeline(real, v.depot, v.order, v.depart)[2]
                if "分遅れる" in p and "車庫" not in p
            ]
            late[name] += bool(wrong)
            stores[name] += len(wrong)
    row = {"width": width}
    for name, routes in plans.items():
        row[f"cost_{name}"] = audit(data, routes)[0]
        row[f"late_{name}"], row[f"stores_{name}"] = late[name] / count, stores[name] / count
    return row


def with_store(data, name, **changes):
    """一つの店だけを変える。"""
    return each(data, lambda s: replace(s, **changes) if s.name == name else s)


TROUBLES = {
    "トラックが車庫ごとに2台しかない": lambda d: CHANGES["車庫ごとの台数"](d, 2),
    "全部の店の需要が7台になり、トラックは合わせて15台": lambda d: replace(
        each(d, lambda s: replace(s, demand=7)),
        depots=(replace(d.depots[0], trucks=8), replace(d.depots[1], trucks=7)),
    ),
    "湾岸店が、4:20までに来てほしいと言う": lambda d: with_store(d, "湾岸店", early=240, late=260),
    "特売で、市場店の需要が14台になる": lambda d: with_store(d, "市場店", demand=14),
    "全部の店が、5:00から5:30の間を望む": lambda d: each(
        d, lambda s: replace(s, early=300, late=330)
    ),
}


def trouble(name):
    """納品できなくなりそうな条件を診断する。"""
    data = TROUBLES[name](read_data())
    found = solve(data)
    row = {"case": name, "status": found.status, "cost": found.cost}
    if found.status == "実行不能":
        report = diagnose(data)
        row |= {f"need_{k}": "不可" if v is None else v for k, v in report.needs.items()}
        row["message"] = report.message()
    return row


def scaling(item):
    """店の数を変えて、ルートの数、書き出す時間、選ぶ時間を測る。"""
    count, stops, sample = item
    rng = random.Random(SEED + 1000 * count + sample)
    data = replace(random_day(rng, count, trucks=(8,)), max_stops=stops)
    started = time.perf_counter()
    routes = list_routes(data)
    row = {"stores": count, "max_stops": stops, "sample": sample, "routes": len(routes)}
    row["list_seconds"] = time.perf_counter() - started
    if len(routes) + len(data.depots) > ROUTE_LIMIT:
        return row | {"status": "上限超え"}
    found = solve(data, routes=routes)
    return row | {
        "status": found.status,
        "pick_seconds": found.seconds,
        "cost": found.cost,
        "bound": found.bound,
    }


def scaling_items():
    """計算時間を測る条件の並び。"""
    return [(n, s, k) for n in (8, 12, 16, 20, 24, 28) for s in (3, 4) for k in range(3)]


JOBS = {
    "scaling": (scaling, scaling_items()),
    "stages": (stage, [(p, n) for p in ("北だけ", "南だけ", "車庫2つ") for n in STAGES]),
    "sweep": (sweep, [(f, v) for f, levels in LEVELS.items() for v in levels]),
    "delay": (delay, (0, 5, 10, 15, 20, 30)),
    "trouble": (trouble, tuple(TROUBLES)),
    "scenarios": (condition, range(100)),
}


def main():
    """検証を行い、結果を output/ に保存する。引数に名前を書けば、その検証だけを行う。"""
    names = sys.argv[1:] or list(JOBS)
    for name in names:
        work, items = JOBS[name]
        if name == "scaling":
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
        "relax": RELAX,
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
