"""どの工程に棚を作り、製品ごとに何日分の変動に備えるかを決める。入口は solve。"""

import csv
import json
import math
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("棚を広げる", "棚を作る工程を増やす", "お客さんへの納期を延ばす", "置けない工程にも置く")


@dataclass(frozen=True)
class Product:
    """製品。sigma は1日の需要の標準偏差（個）、promise はお客さんに約束した納期（日）、
    volume は1個の体積（リットル）。"""

    sigma: float
    promise: int
    volume: float


@dataclass(frozen=True)
class Stage:
    """工程。shelf は棚の費用（円/月）、capacity は棚の容量（リットル）、
    allowed は作りかけの品を置けるなら True。"""

    shelf: int
    capacity: float
    allowed: bool = True


@dataclass(frozen=True)
class Data:
    """入力データ。

    products と stages は名前から Product と Stage への対応。stages は、お客さんに近い順に並べる。
    days と holding は (製品, 工程) から、生産日数と、1個を1か月持つ費用（円）への対応。
    z は安全係数、max_shelves は棚を作る工程の数の上限。
    """

    products: dict
    stages: dict
    days: dict
    holding: dict
    z: float
    max_shelves: int

    def reach(self, p, i):
        """工程 i から素材までの、生産日数の合計。備える日数の上限になる。"""
        names = list(self.stages)
        return sum(self.days[p, k] for k in names[names.index(i) :])

    def stock(self, p, x):
        """製品 p が x 日間の変動に備えて持つ個数。zσ√x。"""
        return self.z * self.products[p].sigma * math.sqrt(x)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。value は1か月の費用（円）。shelves は棚を作る工程、
    cover は (製品, 工程) から備える日数、lead は (製品, 工程) から次に約束する日数への対応。
    extra は緩めた場所と量の一覧。
    """

    status: str
    value: float | None = None
    bound: float | None = None
    shelves: tuple = ()
    cover: dict = field(default_factory=dict)
    lead: dict = field(default_factory=dict)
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
    return gp.Env(params={"OutputFlag": 0, "Threads": 2})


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

    products, stages, routes = (table(f"{n}.csv") for n in ("products", "stages", "routes"))
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        data = Data(
            {
                r["product"]: Product(
                    float(r["sigma_pcs"]), int(r["promise_days"]), float(r["volume_l"])
                )
                for r in products
            },
            {
                r["stage"]: Stage(
                    int(r["shelf_yen"]),
                    float(r["capacity_l"]),
                    {"0": False, "1": True}[r["allowed"]],
                )
                for r in stages
            },
            {(r["product"], r["stage"]): int(r["days"]) for r in routes},
            {(r["product"], r["stage"]): float(r["holding_yen"]) for r in routes},
            settings["z"],
            settings["max_shelves"],
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、値の形が違います: {error}") from error
    sizes = (len(products), len(stages), len(routes))
    if sizes != (len(data.products), len(data.stages), len(data.days)):
        raise ValueError("同じ行が二つ以上あります")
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
        製品と工程の組に抜けがある、または範囲の外の値がある場合。
    """
    if not data.products or not data.stages:
        raise ValueError("製品と工程は、一つ以上書いてください")
    if set(data.days) != {(p, i) for p in data.products for i in data.stages}:
        raise ValueError("製品と工程のすべての組に、生産日数と保管の費用を書いてください")
    if min(data.days.values()) < 0 or min(data.holding.values()) < 0 or data.z < 0:
        raise ValueError("生産日数、保管の費用、安全係数は、0以上にしてください")
    for name, p in data.products.items():
        if p.sigma < 0 or p.promise < 0 or p.volume < 0:
            raise ValueError(f"{name}のばらつき、納期、体積は、0以上にしてください")
    for name, s in data.stages.items():
        if s.shelf < 0 or s.capacity < 0:
            raise ValueError(f"{name}の棚の費用と容量は、0以上にしてください")
    if type(data.max_shelves) is not int or data.max_shelves < 0:
        raise ValueError("棚を作る工程の数は、0以上の整数にしてください")


def solve(data, relax=None, shelves=None, sos=True, relaxed=False, limit_s=30):
    """棚と在庫の費用の合計が最小の、棚の場所と、備える日数を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。指定すると、費用ではなく、緩める量を最小にする。
    shelves : collection of str, optional
        棚を作る工程を決めておくとき、その名前。
    sos : bool
        False なら、折れ線の隣り合う点だけを使う条件（SOS2）を外す。
    relaxed : bool
        True なら整数の条件と SOS2 を外し、下界だけを求める。
    limit_s : float
        求解の制限時間（秒）。

    Returns
    -------
    Result
        求解の結果。
    """
    wide, many, late, anywhere = (relax == name for name in RELAX)
    names = list(data.stages)
    with gp.Model(env=environment()) as model:
        model.Params.TimeLimit = limit_s
        model.Params.MIPGap = 1e-6
        binary = GRB.CONTINUOUS if relaxed else GRB.BINARY
        whole = GRB.CONTINUOUS if relaxed else GRB.INTEGER
        y = {i: model.addVar(ub=1, vtype=binary) for i in names}
        extra, weights, lead = {}, {}, {}
        for i, s in data.stages.items():
            if not s.allowed and not anywhere:
                y[i].UB = 0
            if not s.allowed and anywhere:
                extra[i] = y[i]
            if shelves is not None:
                y[i].LB = y[i].UB = int(i in shelves)
        if many:
            extra["棚の数"] = model.addVar(vtype=GRB.INTEGER)
        if late:
            extra["納期"] = model.addVar(vtype=GRB.INTEGER)
        if shelves is None:
            model.addConstr(gp.quicksum(y.values()) <= data.max_shelves + extra.get("棚の数", 0))
        load = dict.fromkeys(names, 0)
        cost = gp.quicksum(s.shelf * y[i] for i, s in data.stages.items())
        for p, item in data.products.items():
            for i in names:
                lead[p, i] = model.addVar(ub=data.reach(p, i), vtype=whole)
            model.addConstr(lead[p, names[0]] <= item.promise + extra.get("納期", 0))
            for n, i in enumerate(names):
                points = range(data.reach(p, i) + 1)
                w = model.addVars(points, ub=1)
                model.addConstr(w.sum() == 1)
                before = lead[p, names[n + 1]] if n + 1 < len(names) else 0
                model.addConstr(
                    gp.quicksum(k * w[k] for k in points) == before + data.days[p, i] - lead[p, i]
                )
                # 棚がなければ、備える日数は0。
                model.addConstr(w[0] >= 1 - y[i])
                if sos and not relaxed and len(points) > 2:
                    model.addSOS(GRB.SOS_TYPE2, [w[k] for k in points])
                weights[p, i] = w
                pieces = gp.quicksum(data.stock(p, k) * w[k] for k in points)
                load[i] += item.volume * pieces
                cost += data.holding[p, i] * pieces
        for i, s in data.stages.items():
            more = 0
            if wide:
                more = extra[i] = model.addVar()
                most = sum(
                    v.volume * data.stock(p, data.reach(p, i)) for p, v in data.products.items()
                )
                model.addConstr(more <= most * y[i])
            model.addConstr(load[i] <= s.capacity * y[i] + more)
        model.setObjective(gp.quicksum(extra.values()) if relax else cost)
        model.optimize()
        if model.Status == GRB.INFEASIBLE:
            return Result("実行不能", seconds=model.Runtime)
        if not model.SolCount:
            return Result("打切り", seconds=model.Runtime)
        return Result(
            "最適" if model.Status == GRB.OPTIMAL else "打切り",
            model.ObjVal,
            model.ObjVal if relaxed else model.ObjBound,
            tuple(i for i in names if y[i].X > 0.5),
            {
                key: round(sum(k * v.X for k, v in w.items()), 0 if not relaxed else 6)
                for key, w in weights.items()
            },
            {key: round(v.X, 0 if not relaxed else 6) for key, v in lead.items()},
            [(name, v.X) for name, v in extra.items() if v.X > 1e-6],
            model.Runtime,
        )


def current_rule(data):
    """置ける工程すべてに棚を作り、それぞれ、自分の生産日数の分に備える。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple
        棚を作る工程と、(製品, 工程) から備える日数への対応。置けない工程の日数は、次の工程が持つ。
    """
    shelves = tuple(i for i, s in data.stages.items() if s.allowed)
    cover = {}
    for p in data.products:
        waiting = 0
        for i in reversed(data.stages):
            waiting += data.days[p, i]
            cover[p, i] = waiting if i in shelves else 0
            if i in shelves:
                waiting = 0
    return shelves, cover


def audit(data, shelves, cover):
    """棚と備える日数を、モデルを使わずに要望と照らし合わせる。

    Parameters
    ----------
    data : Data
        入力。
    shelves : collection of str
        棚を作る工程。
    cover : dict
        (製品, 工程) から、備える日数への対応。

    Returns
    -------
    dict
        shelf（棚の費用）、stock（在庫の費用）、value（合計、円/月）、load（工程ごとの体積、リットル）、
        lead（製品ごとの、お客さんへの納期）、problems（守れていない要望の一覧）。
    """
    problems, load, lead, stock = [], dict.fromkeys(data.stages, 0.0), {}, 0.0
    for p, item in data.products.items():
        waiting = 0
        for i in reversed(data.stages):
            x = cover[p, i]
            waiting += data.days[p, i] - x
            if x and i not in shelves:
                problems.append(f"{p}: 棚のない{i}に持っている")
            if x < 0 or waiting < 0:
                problems.append(f"{p}: {i}で備える日数が正しくない")
            pieces = data.stock(p, x)
            load[i] += item.volume * pieces
            stock += data.holding[p, i] * pieces
        lead[p] = waiting
        if waiting > item.promise:
            problems.append(f"{p}: 納期が{waiting:g}日になる")
    for i in shelves:
        if not data.stages[i].allowed:
            problems.append(f"{i}には置けない")
        if load[i] > data.stages[i].capacity + 1e-3:
            problems.append(f"{i}の棚に入らない（{load[i]:.0f}リットル）")
    if len(shelves) > data.max_shelves:
        problems.append(f"棚を作る工程が{len(shelves)}か所")
    shelf = sum(data.stages[i].shelf for i in shelves)
    return {
        "shelf": shelf,
        "stock": stock,
        "value": shelf + stock,
        "load": load,
        "lead": lead,
        "problems": problems,
    }
