"""コンテナの鉄道とトラックへの割り当てを、整数多品種流として Gurobi で解く。

鉄道の枠は、12ftコンテナの半分を1とする。費用の単位は円。
"""

import csv
import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("鉄道の枠を増やす", "トラックを増やす", "出荷を見送る")
WAGON = 10  # 貨車1両の枠。12ftコンテナ5個分。


@dataclass(frozen=True)
class Data:
    """入力データ。

    rail は枝 (出発, 到着) から (1枠の費用, 枠) への対応。shipments は品種の番号から
    (出発, 到着, コンテナの種類, 個数, トラック1台の費用) への対応。slots と per_truck は
    種類ごとの、1個が使う枠と、トラック1台に載る個数。trucks は使えるトラックの台数。
    """

    rail: dict
    shipments: dict
    slots: dict
    per_truck: dict
    trucks: int

    @property
    def stations(self):
        """駅の名前を入力の順に返す。"""
        return list(dict.fromkeys(n for arc in self.rail for n in arc))


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。rail は (品種, 枝) から個数、truck は品種から
    (個数, 台数) への対応。extra は緩めた場所から量への対応。bound は目的関数の下界。
    """

    status: str
    cost_yen: float | None = None
    bound: float | None = None
    rail: dict = field(default_factory=dict)
    truck: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)
    seconds: float = 0.0


@cache
def environment():
    """画面出力を止めた Gurobi の環境を作り、使い回す。

    Returns
    -------
    gurobipy.Env
        開始済みの環境。
    """
    return gp.Env(params={"OutputFlag": 0})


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
    rail, shipments = table("rail.csv"), table("shipments.csv")
    try:
        data = Data(
            rail={
                (r["origin"], r["destination"]): (int(r["yen_per_slot"]), int(r["slots"]))
                for r in rail
            },
            shipments={
                r["id"]: (
                    r["origin"],
                    r["destination"],
                    r["kind"],
                    int(r["boxes"]),
                    int(r["truck_yen"]),
                )
                for r in shipments
            },
            **settings,
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、整数でない値があります: {error}") from error
    if (len(rail), len(shipments)) != (len(data.rail), len(data.shipments)):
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
        負の値、知らない駅や種類、出発と到着が同じ荷物がある場合。
    """
    if not data.shipments or not data.rail:
        raise ValueError("荷物か区間がありません")
    names = set(data.stations)
    for k, (origin, destination, kind, boxes, yen) in data.shipments.items():
        if {origin, destination} - names or origin == destination:
            raise ValueError(f"{k}の出発か到着の駅が正しくありません")
        if kind not in data.slots or kind not in data.per_truck:
            raise ValueError(f"{k}のコンテナの種類が settings.json にありません")
        if boxes < 0 or yen < 0:
            raise ValueError(f"{k}の個数か費用が負です")
    if any(i == j or min(v) < 0 for (i, j), v in data.rail.items()):
        raise ValueError("区間の両端が同じか、費用か枠が負です")
    if min(*data.slots.values(), *data.per_truck.values()) < 1 or data.trucks < 0:
        raise ValueError("枠と積載個数は1以上、台数は0以上にしてください")


def build_model(data, relax=None, linear=False):
    """整数多品種流のモデルを作る。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。
    linear : bool
        True なら、整数の条件を外す。

    Returns
    -------
    tuple
        モデル、変数の対応（x, z, n, extra）、費用の式。
    """
    kind = GRB.CONTINUOUS if linear else GRB.INTEGER
    model = gp.Model(env=environment())
    arcs, loads = list(data.rail), list(data.shipments)
    x = model.addVars(loads, arcs, vtype=kind, name="x")
    z = model.addVars(loads, vtype=kind, name="z")
    n = model.addVars(loads, vtype=kind, name="n")
    extra = {}
    if relax == "鉄道の枠を増やす":
        # 不通の区間は増やせない。
        extra = model.addVars([a for a in arcs if data.rail[a][1]], vtype=kind)
    elif relax == "トラックを増やす":
        extra = model.addVars(["全体"], vtype=kind)
    elif relax == "出荷を見送る":
        extra = model.addVars(loads, vtype=kind)
    for k, (origin, destination, size, boxes, _) in data.shipments.items():
        sent = boxes - z[k] - (extra[k] if relax == "出荷を見送る" else 0)
        for i in data.stations:
            into = gp.quicksum(x[k, *a] for a in arcs if a[1] == i)
            out = gp.quicksum(x[k, *a] for a in arcs if a[0] == i)
            net = sent * ((i == destination) - (i == origin))
            model.addConstr(into - out == net, f"flow_{k}_{i}")
        model.addConstr(sent >= 0)
        model.addConstr(z[k] <= data.per_truck[size] * n[k], f"load_{k}")
    for a in arcs:
        used = gp.quicksum(data.slots[data.shipments[k][2]] * x[k, *a] for k in loads)
        more = WAGON * extra[a] if relax == "鉄道の枠を増やす" and a in extra else 0
        model.addConstr(used <= data.rail[a][1] + more, f"cap_{a[0]}_{a[1]}")
    more = extra["全体"] if relax == "トラックを増やす" else 0
    model.addConstr(n.sum() <= data.trucks + more, "trucks")
    cost = gp.quicksum(
        data.rail[a][0] * data.slots[data.shipments[k][2]] * x[k, *a] for k in loads for a in arcs
    ) + gp.quicksum(data.shipments[k][4] * n[k] for k in loads)
    model.setObjective(cost)
    return model, (x, z, n, extra), cost


def solve(data, relax=None, linear=False, time_limit_s=20):
    """費用が最小の割り当てを求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。緩める量を最小にし、その中で費用を最小にする。
    linear : bool
        True なら、整数の条件を外した下界を求める。
    time_limit_s : float
        1回の求解の制限時間（秒）。

    Returns
    -------
    Result
        結果。
    """
    check(data)
    model, (x, z, n, extra), cost = build_model(data, relax, linear)
    model.Params.TimeLimit = time_limit_s
    model.Params.MIPGap = 0
    seconds = 0.0
    if relax:
        amount = gp.quicksum(extra.values())
        model.setObjective(amount)
        model.optimize()
        seconds += model.Runtime
        if model.Status != GRB.OPTIMAL:
            status = "実行不能" if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD) else "打切り"
            return Result(status, seconds=seconds)
        model.addConstr(amount <= round(model.ObjVal))
        model.setObjective(cost)
    model.optimize()
    seconds += model.Runtime
    if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return Result("実行不能", seconds=seconds)
    status = "最適" if model.Status == GRB.OPTIMAL else "打切り"
    if not model.SolCount:
        return Result(status, bound=model.ObjBound, seconds=seconds)

    def value(v):
        return v.X if linear else round(v.X)

    return Result(
        status,
        model.ObjVal if linear else round(model.ObjVal),
        model.ObjVal if linear else model.ObjBound,
        {(k, (i, j)): value(v) for (k, i, j), v in x.items() if v.X > 1e-6},
        {k: (value(z[k]), value(n[k])) for k in data.shipments if n[k].X > 1e-6},
        {k: value(v) for k, v in extra.items() if v.X > 1e-6},
        seconds,
    )


def audit(data, rail, truck):
    """割り当てが要望を守るかを、モデルを使わずに入力から検算する。

    Parameters
    ----------
    data : Data
        入力。
    rail : dict
        (品種, 枝) から個数への対応。
    truck : dict
        品種から (個数, 台数) への対応。

    Returns
    -------
    dict
        費用、区間ごとの使用枠、届かない個数、違反。
    """
    problems, used, missing, cost = [], dict.fromkeys(data.rail, 0), {}, 0
    if any(v < 0 or v != int(v) for v in [*rail.values(), *(u for t in truck.values() for u in t)]):
        problems.append("負の量か、整数でない量がある")
    for (k, a), boxes in rail.items():
        used[a] += data.slots[data.shipments[k][2]] * boxes
    for a, (yen, slots) in data.rail.items():
        cost += yen * used[a]
        if used[a] > slots:
            problems.append(f"{a[0]}→{a[1]}: 枠を超える")
    for k, (origin, destination, kind, boxes, yen) in data.shipments.items():
        balance = dict.fromkeys(data.stations, 0)
        for (load, (i, j)), v in rail.items():
            if load == k:
                balance[i] -= v
                balance[j] += v
        by_truck, trucks = truck.get(k, (0, 0))
        cost += yen * trucks
        if by_truck > trucks * data.per_truck[kind]:
            problems.append(f"{k}: トラックに載りきらない")
        arrived = balance[destination]
        if balance[origin] != -arrived or arrived < 0:
            problems.append(f"{k}: 出した数と着いた数が違う")
        if any(v for i, v in balance.items() if i not in (origin, destination)):
            problems.append(f"{k}: 途中の駅に残る")
        if arrived + by_truck != boxes:
            missing[k] = boxes - arrived - by_truck
    if sum(t for _, t in truck.values()) > data.trucks:
        problems.append("トラックの台数を超える")
    return {"cost_yen": cost, "used": used, "missing": missing, "problems": problems}


if __name__ == "__main__":
    found = solve(read_data())
    print(found.status, found.cost_yen, "円", found.truck)
