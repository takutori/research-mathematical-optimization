"""生産・在庫・配送の計画を、最小費用流として解く。

数量の単位はロット（1ロット=100台、大型トラック約1台分）、費用の単位は千円。
"""

import csv
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

ROOT = Path(__file__).resolve().parents[1]
SOURCE, SINK = "供給元", "計画の終わり"


@dataclass(frozen=True)
class Data:
    """入力データ。

    regular, overtime, minimum は (工場, 週) から量への対応。demand は (地域, 週) から
    量への対応。lanes は (出発, 到着) から (費用, 上限, 所要週) への対応。
    warehouses は倉庫から項目名と値の対応への対応。
    """

    weeks: tuple[str, ...]
    regular_kyen: dict
    overtime_kyen: dict
    regular: dict
    overtime: dict
    minimum: dict
    lanes: dict
    warehouses: dict
    demand: dict

    @property
    def periods(self):
        """週の番号 1, ..., T を返す。"""
        return range(1, len(self.weeks) + 1)

    @property
    def regions(self):
        """地域の名前を入力の順に返す。"""
        return list(dict.fromkeys(r for r, _ in self.demand))


@dataclass(frozen=True)
class Arc:
    """枝。kind は種類、place は表示用の名前、week は使う週。"""

    tail: object
    head: object
    lower: int
    upper: int
    cost: int
    kind: str
    place: str
    week: int


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「未確定」。flow は枝の並びに対応する流量。
    price は点の双対変数、saving は枝の上限を1増やしたときの費用の減り方。
    """

    status: str
    cost_kyen: int | None = None
    flow: tuple[int, ...] = ()
    price: dict = field(default_factory=dict)
    saving: tuple[float, ...] = ()
    seconds: float = 0.0


def read_data(folder=ROOT):
    """入力ファイルを読む。

    Parameters
    ----------
    folder : pathlib.Path
        入力ファイルのあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。

    Raises
    ------
    ValueError
        入力に不備がある場合。
    """

    def table(name):
        with open(folder / name, encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        production = table("production.csv")

        def output(column):
            return {(r["plant"], int(r["week"])): int(r[column]) for r in production}

        lanes = table("lanes.csv")
        demand = table("demand.csv")
        warehouses = table("warehouses.csv")
        data = Data(
            weeks=tuple(settings["weeks"]),
            regular_kyen={p: v["regular_kyen"] for p, v in settings["plants"].items()},
            overtime_kyen={p: v["overtime_kyen"] for p, v in settings["plants"].items()},
            regular=output("regular_lots"),
            overtime=output("overtime_lots"),
            minimum=output("min_lots"),
            lanes={
                (r["origin"], r["destination"]): (
                    int(r["cost_kyen"]),
                    int(r["capacity_lots"]),
                    int(r["lead_weeks"]),
                )
                for r in lanes
            },
            warehouses={
                r["warehouse"]: {k: int(v) for k, v in r.items() if k != "warehouse"}
                for r in warehouses
            },
            demand={(r["region"], int(r["week"])): int(r["lots"]) for r in demand},
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、整数でない値があります: {error}") from error
    sizes = (len(production), len(lanes), len(warehouses), len(demand))
    kept = (len(data.regular), len(data.lanes), len(data.warehouses), len(data.demand))
    if sizes != kept:
        raise ValueError("同じ行が重複しています")
    check(data)
    return data


def check(data):
    """入力の不備を調べる。

    Parameters
    ----------
    data : Data
        入力。

    Raises
    ------
    ValueError
        負の値、週の過不足、知らない名前、下限が上限を超える値、通常生産より
        安い残業がある場合。
    """
    plants, houses, regions = set(data.regular_kyen), set(data.warehouses), set(data.regions)
    names = [*plants, *houses, *regions]
    if len(set(names)) != len(names) or {SOURCE, SINK} & set(names):
        raise ValueError("工場、倉庫、地域の名前が重複しています")
    values = [
        *data.regular_kyen.values(),
        *data.overtime_kyen.values(),
        *data.regular.values(),
        *data.overtime.values(),
        *data.minimum.values(),
        *data.demand.values(),
        *(v for lane in data.lanes.values() for v in lane),
        *(v for house in data.warehouses.values() for v in house.values()),
    ]
    if not data.demand or any(isinstance(v, float) or v < 0 for v in values):
        raise ValueError("量と費用は0以上の整数にしてください")
    if set(data.regular) != {(p, t) for p in plants for t in data.periods}:
        raise ValueError("production.csv の工場と週が、settings.json と合いません")
    if set(data.demand) != {(r, t) for r in regions for t in data.periods}:
        raise ValueError("demand.csv の週に過不足があります")
    for (origin, destination), (_, _, lead) in data.lanes.items():
        first = origin in plants and destination in houses and lead <= 1
        second = origin in houses and destination in regions and lead == 0
        if not (first or second):
            raise ValueError(f"{origin}→{destination} の区間が正しくありません")
    for key, low in data.minimum.items():
        if low > data.regular[key] + data.overtime[key]:
            raise ValueError(f"{key[0]}の{key[1]}週目は、最低生産が能力を超えています")
    if any(data.overtime_kyen[p] < c for p, c in data.regular_kyen.items()):
        raise ValueError("残業の費用は、通常生産の費用以上にしてください")
    for name, house in data.warehouses.items():
        if max(house["safety_lots"], house["final_lots"]) > house["own_lots"]:
            raise ValueError(f"{name}の安全在庫か期末在庫が、自社倉庫の広さを超えています")


def build_network(data):
    """週ごとに点を分けたネットワークを作る。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of (list of Arc, dict)
        枝と、点ごとの需要 b（入る量から出る量を引いた値）。b の合計は0。
    """
    arcs, need = [], {}
    last = len(data.weeks)
    for (plant, t), regular in data.regular.items():
        # 最低生産は通常生産の枝の下限にする。通常生産を超える分は残業の枝に回す。
        low = min(data.minimum[plant, t], regular)
        more = data.minimum[plant, t] - low
        node = (plant, t)
        need[node] = 0
        arcs.append(
            Arc(SOURCE, node, low, regular, data.regular_kyen[plant], "通常生産", plant, t)
        )
        arcs.append(
            Arc(
                SOURCE,
                node,
                more,
                data.overtime[plant, t],
                data.overtime_kyen[plant],
                "残業生産",
                plant,
                t,
            )
        )
    for name, house in data.warehouses.items():
        for t in data.periods:
            node = (name, t)
            need[node] = -(house["initial_lots"] if t == 1 else 0) - (
                house["arriving_lots"] if t == 1 else 0
            )
            final = t == last
            low = max(house["safety_lots"], house["final_lots"]) if final else house["safety_lots"]
            to = SINK if final else (name, t + 1)
            arcs.append(Arc(node, to, low, house["own_lots"], house["own_kyen"], "自社倉庫", name, t))
            arcs.append(
                Arc(node, to, 0, house["outside_lots"], house["outside_kyen"], "外部倉庫", name, t)
            )
    for (region, t), lots in data.demand.items():
        need[region, t] = lots
    plants = set(data.regular_kyen)
    for (origin, destination), (cost, upper, lead) in data.lanes.items():
        kind = "幹線輸送" if origin in plants else "地域配送"
        for t in data.periods:
            if t + lead <= last:
                arcs.append(
                    Arc(
                        (origin, t),
                        (destination, t + lead),
                        0,
                        upper,
                        cost,
                        kind,
                        f"{origin}→{destination}",
                        t,
                    )
                )
    # 供給元には十分な量を置き、使わない分は費用0で計画の終わりへ流す。
    amount = sum(a.upper for a in arcs) + sum(data.demand.values())
    arcs.append(Arc(SOURCE, SINK, 0, amount, 0, "使わない能力", "", last))
    need[SOURCE] = -amount
    need[SINK] = -sum(need.values())
    return arcs, need


def min_cost_flow(arcs, need, time_limit_s=60):
    """下限と上限の付いた最小費用流を、線形計画として解く。

    Parameters
    ----------
    arcs : list of Arc
        枝。
    need : dict
        点ごとの、入る量から出る量を引いた値。
    time_limit_s : float
        制限時間（秒）。

    Returns
    -------
    Result
        最適解と双対変数。

    Notes
    -----
    点と枝の接続行列は完全単模なので、右辺と上下限が整数なら、単体法が返す
    端点は整数になる。
    """
    started = time.perf_counter()
    index = {node: k for k, node in enumerate(need)}
    m = len(arcs)
    rows = [index[a.head] for a in arcs] + [index[a.tail] for a in arcs]
    matrix = coo_matrix(
        (np.r_[np.ones(m), -np.ones(m)], (rows, np.r_[np.arange(m), np.arange(m)])),
        shape=(len(need), m),
    ).tocsr()
    if any(a.lower > a.upper for a in arcs):
        return Result("実行不能", seconds=time.perf_counter() - started)
    found = linprog(
        [a.cost for a in arcs],
        A_eq=matrix,
        b_eq=list(need.values()),
        bounds=np.array([(a.lower, a.upper) for a in arcs], dtype=float),
        method="highs-ds",
        options={"time_limit": time_limit_s},
    )
    seconds = time.perf_counter() - started
    if found.status == 2:
        return Result("実行不能", seconds=seconds)
    if found.status != 0:
        return Result("未確定", seconds=seconds)
    flow = np.rint(found.x).astype(int)
    if np.abs(found.x - flow).max() > 1e-6:
        raise RuntimeError("整数でない解が返りました")
    return Result(
        "最適",
        int(sum(a.cost * int(x) for a, x in zip(arcs, flow, strict=True))),
        tuple(int(x) for x in flow),
        {node: float(found.eqlin.marginals[k]) for node, k in index.items()},
        tuple(float(-v) + 0.0 for v in found.upper.marginals),
        seconds,
    )


def solve(data, time_limit_s=60):
    """費用が最小の生産・在庫・配送の計画を求める。

    Parameters
    ----------
    data : Data
        入力。
    time_limit_s : float
        制限時間（秒）。

    Returns
    -------
    tuple of (Result, list of Arc)
        結果と、流量に対応する枝。
    """
    check(data)
    arcs, need = build_network(data)
    return min_cost_flow(arcs, need, time_limit_s), arcs


def audit(data, arcs, flow):
    """計画が要望を守るかを、ネットワークの式を使わずに入力から検算する。

    Parameters
    ----------
    data : Data
        入力。
    arcs : list of Arc
        枝。種類、名前、週だけを使う。
    flow : sequence of int
        枝の流量。

    Returns
    -------
    dict
        費用、週ごとの在庫、見つかった違反。
    """
    amount = {}
    for arc, x in zip(arcs, flow, strict=True):
        key = (arc.kind, arc.place, arc.week)
        amount[key] = amount.get(key, 0) + x

    def get(kind, place, week):
        return amount.get((kind, place, week), 0)

    problems, cost, stock = [], 0, {}
    if any(x < 0 for x in flow):
        problems.append("負の量がある")
    trunk = {k: v for k, v in data.lanes.items() if k[0] in data.regular_kyen}
    local = {k: v for k, v in data.lanes.items() if k not in trunk}
    for (plant, t), regular in data.regular.items():
        normal, extra = get("通常生産", plant, t), get("残業生産", plant, t)
        cost += normal * data.regular_kyen[plant] + extra * data.overtime_kyen[plant]
        if normal > regular or extra > data.overtime[plant, t]:
            problems.append(f"{plant}{t}週: 能力を超える")
        if normal + extra < data.minimum[plant, t]:
            problems.append(f"{plant}{t}週: 最低生産を下回る")
        if normal + extra != sum(get("幹線輸送", f"{p}→{w}", t) for p, w in trunk if p == plant):
            problems.append(f"{plant}{t}週: 作った量と出した量が違う")
    for (origin, destination), (unit, upper, lead) in data.lanes.items():
        kind = "幹線輸送" if (origin, destination) in trunk else "地域配送"
        for t in data.periods:
            lots = get(kind, f"{origin}→{destination}", t)
            cost += unit * lots
            if lots > upper or (lots and t + lead > len(data.weeks)):
                problems.append(f"{origin}→{destination}{t}週: 輸送枠を超える")
    for name, house in data.warehouses.items():
        level = house["initial_lots"] + house["arriving_lots"]
        for t in data.periods:
            level += sum(
                get("幹線輸送", f"{p}→{w}", t - lane[2])
                for (p, w), lane in trunk.items()
                if w == name
            )
            level -= sum(get("地域配送", f"{w}→{r}", t) for w, r in local if w == name)
            stock[name, t] = level
            own, outside = get("自社倉庫", name, t), get("外部倉庫", name, t)
            cost += own * house["own_kyen"] + outside * house["outside_kyen"]
            if own + outside != level:
                problems.append(f"{name}{t}週: 在庫が合わない")
            if own > house["own_lots"] or outside > house["outside_lots"]:
                problems.append(f"{name}{t}週: 倉庫に入らない")
            low = house["safety_lots"]
            if t == len(data.weeks):
                low = max(low, house["final_lots"])
            if level < low:
                problems.append(f"{name}{t}週: 必要な在庫を下回る")
    for (region, t), lots in data.demand.items():
        if sum(get("地域配送", f"{w}→{r}", t) for w, r in local if r == region) != lots:
            problems.append(f"{region}{t}週: 需要と届く量が違う")
    return {"cost_kyen": cost, "stock": stock, "problems": problems}


if __name__ == "__main__":
    found, _ = solve(read_data())
    print(found.status, found.cost_kyen, "千円")
