"""定期便の区間と便数を、整数の便数を持つネットワーク設計問題として Gurobi で解く。

量の単位はパレット、便数は1週間の片道の便、費用は円。
"""

import csv
import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("便の上限を増やす", "着車の上限を増やす", "便と着車の上限を増やす", "出荷を見送る")


@dataclass(frozen=True)
class Data:
    """入力データ。

    lanes は区間 (出発, 到着) から1便の費用、demand は (工場, 倉庫) から枚数への対応。
    size は1便に積める枚数、handling は積み替え1枚の費用、trips は便数の上限、arrivals は
    倉庫から着車の上限への対応。
    """

    lanes: dict
    demand: dict
    size: int
    handling: int
    trips: int
    arrivals: dict

    @property
    def plants(self):
        """工場を入力の順に返す。"""
        return list(dict.fromkeys(p for p, _ in self.demand))

    def usable(self, commodity):
        """荷物が通れる区間を返す。ほかの工場から出る区間と、着いた倉庫から出る区間を除く。"""
        plant, warehouse = commodity
        return [
            (i, j)
            for i, j in self.lanes
            if (i == plant or i in self.arrivals) and i != warehouse
        ]


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。trips は区間から便数、flow は (荷物, 区間) から
    枚数への対応。extra は緩めた場所から量への対応。bound は目的関数の下界。
    """

    status: str
    cost_yen: float | None = None
    bound: float | None = None
    trips: dict = field(default_factory=dict)
    flow: dict = field(default_factory=dict)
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
    return gp.Env(params={"OutputFlag": 0, "Threads": 4})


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

    lanes, demand = table("lanes.csv"), table("demand.csv")
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        data = Data(
            lanes={(r["origin"], r["destination"]): int(r["yen_per_trip"]) for r in lanes},
            demand={(r["plant"], r["warehouse"]): int(r["pallets"]) for r in demand},
            size=settings["pallets_per_trip"],
            handling=settings["handling_yen_per_pallet"],
            trips=settings["max_trips"],
            arrivals=settings["arrivals_per_week"],
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、整数でない値があります: {error}") from error
    if (len(lanes), len(demand)) != (len(data.lanes), len(data.demand)):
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
        負の値、知らない拠点、工場に着く区間がある場合。
    """
    if not data.demand:
        raise ValueError("荷物がありません")
    values = [*data.lanes.values(), *data.demand.values(), *data.arrivals.values()]
    if min([*values, data.handling, data.trips]) < 0 or data.size < 1:
        raise ValueError("量・費用・上限は0以上、1便に積める枚数は1以上にしてください")
    plants = set(data.plants)
    if plants & set(data.arrivals) or any(w not in data.arrivals for _, w in data.demand):
        raise ValueError("工場と倉庫の名前が重なるか、着車の上限のない倉庫があります")
    for i, j in data.lanes:
        if i == j or i not in plants | set(data.arrivals) or j not in data.arrivals:
            raise ValueError(f"{i}→{j}: 拠点が分からないか、工場に着く区間です")


def build_model(data, relax=None, linear=False, strong=True):
    """便数と荷物の流れを決めるモデルを作る。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。
    linear : bool
        True なら、整数の条件を外す。
    strong : bool
        True なら、荷物ごとの強い不等式を加える。答えは変わらない。

    Returns
    -------
    tuple
        モデル、変数の対応（x, y, extra）、費用の式。extra は名前から変数への対応。
    """
    model = gp.Model(env=environment())
    kind = GRB.CONTINUOUS if linear else GRB.INTEGER
    items = {k: b for k, b in data.demand.items() if b}
    keys = [(k, a) for k in items for a in data.usable(k)]
    x = model.addVars(len(keys), vtype=kind, name="x")
    x = {key: x[n] for n, key in enumerate(keys)}
    y = model.addVars(list(data.lanes), vtype=kind, name="y")
    refuse, more, bays = {}, None, {}
    if relax == "出荷を見送る":
        refuse = {k: model.addVar(vtype=kind, ub=b, name=f"refuse_{k}") for k, b in items.items()}
    if relax in ("便の上限を増やす", "便と着車の上限を増やす"):
        more = model.addVar(vtype=kind, name="more")
    if relax in ("着車の上限を増やす", "便と着車の上限を増やす"):
        bays = {i: model.addVar(vtype=kind, name=f"bays_{i}") for i in data.arrivals}
    for k, b in items.items():
        usable = data.usable(k)
        for i in dict.fromkeys([*k, *(i for a in usable for i in a)]):
            inflow = gp.quicksum(x[k, a] for a in usable if a[1] == i)
            outflow = gp.quicksum(x[k, a] for a in usable if a[0] == i)
            need = {k[1]: 1, k[0]: -1}.get(i, 0) * (b - refuse.get(k, 0))
            model.addConstr(inflow - outflow == need)
        if strong:
            for a in usable:
                model.addConstr(x[k, a] <= min(b, data.size) * y[a])
    for a in data.lanes:
        load = gp.quicksum(x[k, a] for k in items if (k, a) in x)
        model.addConstr(load <= data.size * y[a])
    for i, limit in data.arrivals.items():
        model.addConstr(y.sum("*", i) <= limit + bays.get(i, 0))
    model.addConstr(y.sum() <= data.trips + (more if more is not None else 0))
    cost = gp.quicksum(c * y[a] for a, c in data.lanes.items()) + data.handling * gp.quicksum(
        v for (_, a), v in x.items() if a[0] in data.arrivals
    )
    model.setObjective(cost)
    extra = {f"{i}の着車（便）": v for i, v in bays.items()}
    extra |= {f"{p}→{w}（枚）": v for (p, w), v in refuse.items()}
    if more is not None:
        extra["全体（便）"] = more
    return model, (x, y, extra), cost


def solve(data, relax=None, linear=False, time_limit_s=20, strong=True):
    """費用が最小の便数と荷物の流れを求める。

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
    strong : bool
        True なら、荷物ごとの強い不等式を加える。

    Returns
    -------
    Result
        結果。
    """
    check(data)
    model, (x, y, extra), cost = build_model(data, relax, linear, strong)
    model.Params.TimeLimit = time_limit_s
    model.Params.MIPGap = 0
    model.Params.MIPGapAbs = 0.99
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

    flow = {key: value(v) for key, v in x.items() if v.X > 1e-6}
    trips = {a: value(v) for a, v in y.items() if v.X > 1e-6}
    return Result(
        status,
        model.ObjVal if linear else audit(data, trips, flow)["cost_yen"],
        model.ObjVal if linear else model.ObjBound,
        trips,
        flow,
        {name: value(v) for name, v in extra.items() if v.X > 1e-6},
        seconds,
    )


def audit(data, trips, flow):
    """計画が要望を守るかを、モデルを使わずに入力から検算する。

    Parameters
    ----------
    data : Data
        入力。
    trips : dict
        区間から便数への対応。
    flow : dict
        (荷物, 区間) から枚数への対応。

    Returns
    -------
    dict
        費用、区間ごとの枚数 load、倉庫ごとの着車 arrivals、積み替えの枚数 moved、
        届かない枚数 missing、違反 problems。
    """
    problems, load, net, moved = [], dict.fromkeys(data.lanes, 0), {}, 0
    if any(v < 0 or v != int(v) for v in [*trips.values(), *flow.values()]):
        problems.append("負の量か、整数でない量がある")
    if any(a not in data.lanes for a in [*trips, *(a for _, a in flow)]):
        problems.append("ない区間を使っている")
        return {"cost_yen": None, "problems": problems, "missing": {}}
    for (k, (i, j)), v in flow.items():
        load[i, j] += v
        net[k, i] = net.get((k, i), 0) - v
        net[k, j] = net.get((k, j), 0) + v
        moved += v if i in data.arrivals else 0
    missing = {}
    for k, b in data.demand.items():
        arrived = net.pop((k, k[1]), 0)
        if arrived != -net.pop((k, k[0]), 0):
            problems.append(f"{k[0]}→{k[1]}: 出た量と着いた量が違う")
        if arrived != b:
            missing[k] = b - arrived
    if any(net.values()):
        problems.append("途中で荷物が増減している")
    count = dict.fromkeys(data.arrivals, 0)
    for a, v in trips.items():
        count[a[1]] += v
    problems += [
        f"{i}→{j}: 便に積み切れない" for (i, j), v in load.items() if v > data.size * trips.get((i, j), 0)
    ]
    problems += [f"{i}: 着車の上限を超える" for i, v in count.items() if v > data.arrivals[i]]
    if sum(trips.values()) > data.trips:
        problems.append("便の上限を超える")
    return {
        "cost_yen": sum(data.lanes[a] * v for a, v in trips.items()) + data.handling * moved,
        "load": load,
        "arrivals": count,
        "moved": moved,
        "missing": missing,
        "problems": problems,
    }


if __name__ == "__main__":
    found = solve(read_data())
    print(found.status, found.cost_yen, "円", found.trips)
