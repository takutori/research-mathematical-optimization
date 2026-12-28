"""設備を区画に置く配置を、2次割当問題として解く。入口は propose。

距離が碁盤の目の道のりであることを使い、変数の掛け算を「仕切り線をまたぐかどうか」に直す。
"""

import csv
import json
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import cache
from itertools import pairwise
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

from .tabu import search

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("動かす台数を増やす", "床を補強する", "離す決まりを外す", "固定を外す")


@dataclass(frozen=True)
class Machine:
    """設備。zone は今の区画、fixed は動かせないか、heavy は強い床が要るか。"""

    zone: str
    fixed: bool = False
    heavy: bool = False


@dataclass(frozen=True)
class Zone:
    """区画。x と y は中心の位置（m）、strong は床が強いか、usable は使えるか。"""

    x: float
    y: float
    strong: bool = False
    usable: bool = True


@dataclass(frozen=True)
class Data:
    """入力データ。

    machines と zones は名前から Machine と Zone への対応。products は製品から
    (1日のパレット数, 通る設備の並び) への対応。apart は隣どうしに置けない設備の組、
    max_moves は一度の工事で動かせる設備の台数。
    """

    machines: dict
    zones: dict
    products: dict
    apart: tuple
    max_moves: int

    def flows(self):
        """設備の組から、間を運ぶ1日のパレット数への対応を返す。向きは区別しない。"""
        total = Counter()
        for pallets, route in self.products.values():
            for a, b in pairwise(route):
                total[tuple(sorted((a, b)))] += pallets
        return {pair: value for pair, value in total.items() if value}

    def distance(self, k, m):
        """区画 k と m の中心の間の、通路に沿った距離（m）を返す。"""
        a, b = self.zones[k], self.zones[m]
        return abs(a.x - b.x) + abs(a.y - b.y)

    def neighbors(self, k):
        """区画 k と辺で接する区画を返す。"""
        xs = sorted({z.x for z in self.zones.values()})
        ys = sorted({z.y for z in self.zones.values()})
        a = self.zones[k]
        return [
            m
            for m, b in self.zones.items()
            if abs(xs.index(a.x) - xs.index(b.x)) + abs(ys.index(a.y) - ys.index(b.y)) == 1
        ]

    def allowed(self, i):
        """設備 i を単独で考えたときに、置ける区画を返す。"""
        it = self.machines[i]
        return [
            k
            for k, z in self.zones.items()
            if z.usable and (z.strong or not it.heavy) and (k == it.zone or not it.fixed)
        ]

    def current(self):
        """今の配置を、設備から区画への対応で返す。"""
        return {i: it.zone for i, it in self.machines.items()}


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。value は1日の運搬量（パレット・m）、bound は
    その下界。plan は設備から区画への対応、extra は緩めた場所の一覧。
    """

    status: str
    value: float | None = None
    bound: float | None = None
    plan: dict = field(default_factory=dict)
    extra: list = field(default_factory=list)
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

    def flag(text):
        if text not in ("0", "1"):
            raise ValueError(f"0か1でない値 {text!r}")
        return text == "1"

    machines, zones, products = (table(f"{n}.csv") for n in ("machines", "zones", "products"))
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        data = Data(
            {
                r["machine"]: Machine(r["current_zone"], flag(r["fixed"]), flag(r["heavy"]))
                for r in machines
            },
            {
                r["zone"]: Zone(
                    float(r["x_m"]), float(r["y_m"]), flag(r["strong"]), flag(r["usable"])
                )
                for r in zones
            },
            {r["product"]: (float(r["pallets"]), tuple(r["route"].split(";"))) for r in products},
            tuple(tuple(pair) for pair in settings["apart"]),
            settings["max_moves"],
        )
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ValueError(f"入力の項目が足りないか、値の形が違います: {error}") from error
    if (len(machines), len(zones), len(products)) != (
        len(data.machines),
        len(data.zones),
        len(data.products),
    ):
        raise ValueError("同じ名前の設備、区画、製品があります")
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
        知らない名前、重なった区画、範囲の外の値がある場合。
    """
    if not data.machines:
        raise ValueError("設備がありません")
    for i, it in data.machines.items():
        if it.zone not in data.zones:
            raise ValueError(f"設備{i}の今の区画{it.zone}は、区画の表にありません")
    if len({it.zone for it in data.machines.values()}) < len(data.machines):
        raise ValueError("同じ区画に、二つの設備があります")
    if len({(z.x, z.y) for z in data.zones.values()}) < len(data.zones):
        raise ValueError("中心の位置が同じ区画があります")
    for name, (pallets, route) in data.products.items():
        if not 0 <= pallets < float("inf"):
            raise ValueError(f"製品{name}のパレット数は、0以上の数にしてください")
        if len(route) < 2 or any(a == b for a, b in pairwise(route)):
            raise ValueError(f"製品{name}の道順は、違う設備を2つ以上並べてください")
        if unknown := set(route) - set(data.machines):
            raise ValueError(f"製品{name}の道順に、知らない設備{sorted(unknown)}があります")
    for pair in data.apart:
        if len(pair) != 2 or len(set(pair)) != 2 or set(pair) - set(data.machines):
            raise ValueError(f"離す組{pair}は、違う設備の名前を2つ書いてください")
    if type(data.max_moves) is not int or data.max_moves < 0:
        raise ValueError("動かせる台数は、0以上の整数にしてください")


def cuts(data):
    """隣り合う列、行の間に引いた仕切り線を作る。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    list of tuple
        (またぐ距離（m）, 線の手前にある区画の集合)。
    """
    lines = []
    for axis in ("x", "y"):
        marks = sorted({getattr(z, axis) for z in data.zones.values()})
        for low, high in pairwise(marks):
            before = {k for k, z in data.zones.items() if getattr(z, axis) <= low}
            lines.append((high - low, before))
    return lines


def solve(data, relax=None, time_limit_s=60, form="cuts", relaxed=False, start=None):
    """運搬量が最小の配置を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。指定すると、運搬量ではなく、緩める量の合計を最小にする。
    time_limit_s : float
        求解の制限時間（秒）。
    form : str
        "cuts" は仕切り線による式、"pairs" は区画の組ごとに変数を作る式。
    relaxed : bool
        True なら整数の条件を外し、下界だけを求める。
    start : dict, optional
        最初に渡す配置。設備から区画への対応。

    Returns
    -------
    Result
        求解の結果。
    """
    kind = GRB.CONTINUOUS if relaxed else GRB.BINARY
    with gp.Model(env=environment()) as model:
        model.Params.TimeLimit = time_limit_s
        x, extra = {}, {}
        free = relax == "固定を外す"
        for i, it in data.machines.items():
            for k, z in data.zones.items():
                weak = it.heavy and not z.strong
                if (
                    z.usable
                    and (not weak or relax == "床を補強する")
                    and (k == it.zone or not it.fixed or free)
                ):
                    x[i, k] = model.addVar(ub=1, vtype=kind)
        here = {i: [k for k in data.zones if (i, k) in x] for i in data.machines}
        for i in data.machines:
            model.addConstr(gp.quicksum(x[i, k] for k in here[i]) == 1)
        for k in data.zones:
            model.addConstr(gp.quicksum(x[i, k] for i in data.machines if (i, k) in x) <= 1)
        kept = gp.quicksum(x[i, it.zone] for i, it in data.machines.items() if (i, it.zone) in x)
        more = 0
        if relax == "動かす台数を増やす":
            more = extra["設備"] = model.addVar(vtype=GRB.INTEGER)
        model.addConstr(len(data.machines) - kept <= data.max_moves + more)
        for a, b in data.apart:
            slack = 0
            if relax == "離す決まりを外す":
                slack = extra[f"{a}と{b}"] = model.addVar(vtype=GRB.BINARY)
            for k in here[a]:
                near = gp.quicksum(x[b, m] for m in data.neighbors(k) if (b, m) in x)
                model.addConstr(x[a, k] + near <= 1 + slack)
        if relax == "床を補強する":
            for k, z in data.zones.items():
                if not z.strong:
                    extra[k] = model.addVar(vtype=GRB.BINARY)
                    heavy = [i for i, it in data.machines.items() if it.heavy and (i, k) in x]
                    model.addConstr(gp.quicksum(x[i, k] for i in heavy) <= extra[k])
        if free:
            for i, it in data.machines.items():
                if it.fixed:
                    extra[i] = model.addVar(vtype=GRB.BINARY)
                    stay = x.get((i, it.zone), 0)
                    model.addConstr(1 - stay <= extra[i])
        if relax:
            goal = gp.quicksum(extra.values())
        elif form == "cuts":
            goal = by_cuts(data, model, x)
        else:
            goal = by_pairs(data, model, x, here)
        model.setObjective(goal)
        for (i, k), v in x.items() if start else ():
            v.Start = start[i] == k
        model.optimize()
        if model.Status == GRB.INFEASIBLE:
            return Result("実行不能", seconds=model.Runtime)
        if not model.SolCount:
            return Result("打切り", seconds=model.Runtime)
        return Result(
            "最適" if model.Status == GRB.OPTIMAL else "打切り",
            model.ObjVal,
            model.ObjVal if relaxed else model.ObjBound,
            {} if relaxed else {i: k for (i, k), v in x.items() if v.X > 0.5},
            [(name, round(v.X)) for name, v in extra.items() if v.X > 0.5],
            model.Runtime,
        )


def propose(data, rounds=5000, seed=0, time_limit_s=30):
    """タブーサーチで配置を見つけ、Gurobi で最適かどうかを確かめる。

    Parameters
    ----------
    data : Data
        入力。
    rounds, seed : int
        タブーサーチの反復回数と乱数の種。
    time_limit_s : float
        Gurobi の制限時間（秒）。

    Returns
    -------
    Result
        二つのうち良い方の配置。status が「最適」なら、それより良い配置はない。
    """
    found = search(data, rounds, seed)
    result = solve(data, start=found.plan, time_limit_s=time_limit_s)
    better = found.plan and (result.value is None or found.value < result.value)
    if result.status == "打切り" and better:
        return replace(result, value=found.value, plan=found.plan)
    return result


def by_cuts(data, model, x):
    """設備の組が仕切り線をまたぐかどうかの変数で、運搬量を書く。

    Parameters
    ----------
    data : Data
        入力。
    model : gurobipy.Model
        変数と制約を足すモデル。
    x : dict
        (設備, 区画) から配置の変数への対応。

    Returns
    -------
    gurobipy.LinExpr
        1日の運搬量（パレット・m）。
    """
    total = gp.LinExpr()
    for wide, before in cuts(data):
        side = {
            i: gp.quicksum(x[i, k] for k in data.zones if k in before and (i, k) in x)
            for i in data.machines
        }
        for (i, j), pallets in data.flows().items():
            u = model.addVar(obj=0)
            model.addConstr(u >= side[i] - side[j])
            model.addConstr(u >= side[j] - side[i])
            total += pallets * wide * u
    return total


def by_pairs(data, model, x, here):
    """設備の組と区画の組ごとの変数で、運搬量を書く。

    Parameters
    ----------
    data : Data
        入力。
    model : gurobipy.Model
        変数と制約を足すモデル。
    x : dict
        (設備, 区画) から配置の変数への対応。
    here : dict
        設備から、変数のある区画の一覧への対応。

    Returns
    -------
    gurobipy.LinExpr
        1日の運搬量（パレット・m）。
    """
    total = gp.LinExpr()
    for (i, j), pallets in data.flows().items():
        y = {(k, m): model.addVar() for k in here[i] for m in here[j] if k != m}
        for k in here[i]:
            model.addConstr(gp.quicksum(y[k, m] for m in here[j] if k != m) == x[i, k])
        for m in here[j]:
            model.addConstr(gp.quicksum(y[k, m] for k in here[i] if k != m) == x[j, m])
        total += pallets * gp.quicksum(data.distance(k, m) * v for (k, m), v in y.items())
    return total


def audit(data, plan):
    """配置を、モデルを使わずに要望と照らし合わせる。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        設備から区画への対応。

    Returns
    -------
    dict
        value は製品の道順をたどって足した運搬量（パレット・m）、moved は動かした設備、
        problems は守れていない要望の一覧。
    """
    problems = [f"{i}の置き場所がない" for i in data.machines if plan.get(i) not in data.zones]
    if problems:
        return {"value": None, "moved": [], "problems": problems}
    for k, count in Counter(plan.values()).items():
        if count > 1:
            problems.append(f"{k}に設備が{count}台ある")
    moved = [i for i, it in data.machines.items() if plan[i] != it.zone]
    for i, it in data.machines.items():
        zone = data.zones[plan[i]]
        if not zone.usable:
            problems.append(f"{i}が、使えない{plan[i]}にある")
        if it.heavy and not zone.strong:
            problems.append(f"{i}が、床の弱い{plan[i]}にある")
        if it.fixed and i in moved:
            problems.append(f"動かせない{i}を動かした")
    if len(moved) > data.max_moves:
        problems.append(f"{len(moved)}台動かした。上限は{data.max_moves}台")
    for a, b in data.apart:
        if plan[b] in data.neighbors(plan[a]):
            problems.append(f"{a}と{b}が隣どうし")
    value = sum(
        pallets * data.distance(plan[a], plan[b])
        for pallets, route in data.products.values()
        for a, b in pairwise(route)
    )
    return {"value": value, "moved": moved, "problems": problems}
