"""荷物の行き先表とトラックの台数を、サービスネットワーク設計問題として Gurobi で解く。

量の単位はカゴ台車、台数は一晩の片道の便、費用は円。
"""

import csv
import json
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("トラックを増やす", "積み替えの能力を増やす", "トラックと能力を増やす", "荷物を翌日に回す")


@dataclass(frozen=True)
class Data:
    """入力データ。

    lanes は区間 (出発, 到着) から1台の費用、demand は (出発, 着地) から量への対応。
    size は1台に積める量、handling は積み替え1つの費用、trucks は台数の上限、transfers は
    1つの荷物の積み替え回数の上限、capacity は拠点から積み替えられる量への対応。
    hub は拠点から、現行ルールで使う中継拠点への対応。
    """

    lanes: dict
    demand: dict
    size: int
    handling: int
    trucks: int
    transfers: int
    capacity: dict
    hub: dict

    @property
    def nodes(self):
        """拠点を入力の順に返す。"""
        return list(self.capacity)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。table は (今いる拠点, 着地) から次の拠点への対応。
    trucks は区間から台数への対応。left は (出発, 着地) から翌日に回す量への対応。
    extra は緩めた場所から量への対応。bound は目的関数の下界。
    """

    status: str
    cost_yen: float | None = None
    bound: float | None = None
    table: dict = field(default_factory=dict)
    trucks: dict = field(default_factory=dict)
    left: dict = field(default_factory=dict)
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
            lanes={(r["origin"], r["destination"]): int(r["yen_per_truck"]) for r in lanes},
            demand={(r["origin"], r["destination"]): int(r["boxes"]) for r in demand},
            size=settings["boxes_per_truck"],
            handling=settings["handling_yen_per_box"],
            trucks=settings["max_trucks"],
            transfers=settings["max_transfers"],
            capacity=settings["transfer_capacity"],
            hub=settings["hub_of"],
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
        負の値、知らない拠点、出発と着地が同じ行がある場合。
    """
    nodes = set(data.capacity)
    if not data.demand or not data.lanes:
        raise ValueError("荷物か区間がありません")
    if any(i == j or not {i, j} <= nodes for i, j in [*data.lanes, *data.demand]):
        raise ValueError("知らない拠点があるか、出発と着地が同じです")
    if set(data.hub) != nodes or not set(data.hub.values()) <= nodes:
        raise ValueError("中継拠点の指定に過不足があります")
    values = [*data.lanes.values(), *data.demand.values(), *data.capacity.values()]
    if min([*values, data.handling, data.trucks, data.transfers]) < 0 or data.size < 1:
        raise ValueError("量・費用・上限は0以上、1台に積める量は1以上にしてください")


def reachable(data):
    """積み替えの回数の上限の中で、区間をたどって届く組を返す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    set of tuple
        (出発, 着地) の組。
    """
    pairs = set()
    for o in data.nodes:
        reached = {o}
        for _ in range(data.transfers + 1):
            reached |= {j for i, j in data.lanes if i in reached}
        pairs |= {(o, d) for d in reached if d != o}
    return pairs


def build_model(data, relax=None, linear=False, strong=True):
    """行き先表と台数を決めるモデルを作る。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。
    linear : bool
        True なら、整数の条件を外す。
    strong : bool
        True なら、拠点の集まりごとに出る台数の下限を加える。答えは変わらない。

    Returns
    -------
    tuple
        モデル、変数の対応（w, f, y, extra, left）、費用の式。
    """
    model = gp.Model(env=environment())
    whole, binary = (GRB.CONTINUOUS,) * 2 if linear else (GRB.INTEGER, GRB.BINARY)
    nodes, pairs = data.nodes, reachable(data)
    t = {(i, d): data.demand.get((i, d), 0) for i in nodes for d in nodes if i != d}
    keys = [(i, j, d) for i, j in data.lanes for d in nodes if d != i]
    w = model.addVars(keys, vtype=binary, ub=1, name="w")
    f = model.addVars(keys, name="f")
    y = model.addVars(list(data.lanes), vtype=whole, name="y")
    hop = model.addVars(list(t), lb=1, ub=data.transfers + 1, name="hop")
    left, bays, more = {}, {}, None
    if relax == "荷物を翌日に回す":
        left = {k: model.addVar(vtype=whole, ub=v, name="left") for k, v in t.items() if v}
    if relax in ("トラックを増やす", "トラックと能力を増やす"):
        more = model.addVar(vtype=whole, name="more")
    if relax in ("積み替えの能力を増やす", "トラックと能力を増やす"):
        bays = {i: model.addVar(vtype=whole, name="bays") for i in nodes}
    for (i, d), boxes in t.items():
        model.addConstr(w.sum(i, "*", d) == int((i, d) in pairs))
        into = f.sum("*", i, d)
        model.addConstr(f.sum(i, "*", d) - into == boxes - left.get((i, d), 0))
    for i, j, d in keys:
        # 拠点 j から出る荷物は、i を先に通ることはない。
        most = sum(v for (o, e), v in t.items() if e == d and o != j)
        model.addConstr(f[i, j, d] <= most * w[i, j, d])
        if j != d:
            model.addConstr(
                hop[i, d] >= hop[j, d] + 1 - (data.transfers + 1) * (1 - w[i, j, d])
            )
    for i, j in data.lanes:
        model.addConstr(f.sum(i, j, "*") <= data.size * y[i, j])
    for i in nodes:
        model.addConstr(y.sum(i, "*") == y.sum("*", i))
        moved = gp.quicksum(f[key] for key in keys if key[1] == i and key[2] != i)
        model.addConstr(moved <= data.capacity[i] + bays.get(i, 0))
    for part in cuts(nodes) if strong else []:
        # 拠点の集まりから外へ出る荷物は、必ず境目の区間を通る。
        leaving = {k: v for k, v in t.items() if k[0] in part and k[1] not in part}
        out = sum(leaving.values())
        if not out:
            continue
        least = -(-out // data.size)
        # least 台目に載る量。これだけ翌日に回すと、1台減らせる。
        last = out - data.size * (least - 1)
        later = gp.quicksum(left[k] for k in leaving if k in left)
        crossing = gp.quicksum(y[i, j] for i, j in data.lanes if i in part and j not in part)
        model.addConstr(crossing + later / last >= least)
    model.addConstr(y.sum() <= data.trucks + (more if more is not None else 0))
    cost = gp.quicksum(c * y[a] for a, c in data.lanes.items()) + data.handling * gp.quicksum(
        f[i, j, d] for i, j, d in keys if j != d
    )
    model.setObjective(cost)
    extra = {f"{i}の積み替え（台車）": v for i, v in bays.items()}
    extra |= {f"{i}→{d}（台車）": v for (i, d), v in left.items()}
    if more is not None:
        extra["全体（台）"] = more
    return model, (w, f, y, extra, left), cost


def cuts(nodes):
    """空でも全体でもない、拠点の集まりをすべて返す。

    Parameters
    ----------
    nodes : list of str
        拠点。

    Returns
    -------
    list of set
        拠点の集まり。
    """
    return [
        {n for b, n in enumerate(nodes) if mask >> b & 1} for mask in range(1, 2 ** len(nodes) - 1)
    ]


def solve(data, relax=None, linear=False, time_limit_s=20, strong=True):
    """費用が最小の行き先表と台数を求める。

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
        True なら、拠点の集まりごとに出る台数の下限を加える。

    Returns
    -------
    Result
        結果。

    Notes
    -----
    緩める量の最小化が時間内に終わらなければ「打切り」とし、見つかった中で最小の量を返す。
    """
    check(data)
    model, (w, _, y, extra, left), cost = build_model(data, relax, linear, strong)
    model.Params.TimeLimit = time_limit_s
    model.Params.MIPGap = 0
    model.Params.MIPGapAbs = 0.99
    seconds, proved = 0.0, True
    if relax:
        amount = gp.quicksum(extra.values())
        model.setObjective(amount)
        model.optimize()
        seconds += model.Runtime
        proved = model.Status == GRB.OPTIMAL
        if not model.SolCount:
            status = "実行不能" if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD) else "打切り"
            return Result(status, seconds=seconds)
        model.addConstr(amount <= round(model.ObjVal))
        model.setObjective(cost)
    model.optimize()
    seconds += model.Runtime
    if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return Result("実行不能", seconds=seconds)
    status = "最適" if proved and model.Status == GRB.OPTIMAL else "打切り"
    if not model.SolCount:
        return Result(status, bound=model.ObjBound, seconds=seconds)
    if linear:
        return Result(status, model.ObjVal, model.ObjVal, seconds=seconds)
    table = {(i, d): j for (i, j, d), v in w.items() if v.X > 0.5}
    trucks = {a: round(v.X) for a, v in y.items() if v.X > 0.5}
    rest = {k: round(v.X) for k, v in left.items() if v.X > 0.5}
    return Result(
        status,
        audit(data, table, trucks, rest)["cost_yen"],
        model.ObjBound,
        table,
        trucks,
        rest,
        {name: round(v.X) for name, v in extra.items() if v.X > 0.5},
        seconds,
    )


def audit(data, table, trucks, left=None):
    """計画が要望を守るかを、モデルを使わずに、荷物を1種類ずつたどって検算する。

    Parameters
    ----------
    data : Data
        入力。
    table : dict
        (今いる拠点, 着地) から次の拠点への対応。
    trucks : dict
        区間から台数への対応。
    left : dict, optional
        (出発, 着地) から翌日に回す量への対応。

    Returns
    -------
    dict
        費用、荷物ごとの経路 paths、区間ごとの量 load、拠点ごとの積み替え moved、違反 problems。
    """
    problems, load = [], dict.fromkeys(data.lanes, 0)
    moved, paths, left = dict.fromkeys(data.nodes, 0), {}, left or {}
    for (o, d), boxes in data.demand.items():
        amount, path = boxes - left.get((o, d), 0), [o]
        if not amount:
            continue
        while path[-1] != d and len(path) <= len(data.nodes):
            step = (path[-1], table.get((path[-1], d)))
            if step not in data.lanes:
                problems.append(f"{o}→{d}: {step[0]}の先の行き先がない")
                break
            path.append(step[1])
        if path[-1] != d:
            problems.append(f"{o}→{d}: 届かない")
            continue
        if len(path) - 2 > data.transfers:
            problems.append(f"{o}→{d}: 積み替えの回数を超える")
        paths[o, d] = path
        for a in pairwise(path):
            load[a] += amount
        for i in path[1:-1]:
            moved[i] += amount
    if any(v < 0 or v != int(v) or a not in data.lanes for a, v in trucks.items()):
        problems.append("台数が正しくない")
    for i, j in data.lanes:
        if load[i, j] > data.size * trucks.get((i, j), 0):
            problems.append(f"{i}→{j}: 積み切れない")
    for i in data.nodes:
        gone = sum(v for a, v in trucks.items() if a[0] == i)
        if gone != sum(v for a, v in trucks.items() if a[1] == i):
            problems.append(f"{i}: 出る台数と着く台数が違う")
        if moved[i] > data.capacity[i]:
            problems.append(f"{i}: 積み替えの能力を超える")
    if sum(trucks.values()) > data.trucks:
        problems.append("トラックの上限を超える")
    cost = sum(data.lanes[a] * v for a, v in trucks.items() if a in data.lanes)
    return {
        "cost_yen": cost + data.handling * sum(moved.values()),
        "paths": paths,
        "load": load,
        "moved": moved,
        "problems": problems,
    }


if __name__ == "__main__":
    found = solve(read_data())
    print(found.status, found.cost_yen, "円", found.trucks)
