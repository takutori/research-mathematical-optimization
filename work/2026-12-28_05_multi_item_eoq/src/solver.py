"""品目ごとに、何週おきに発注し、どの週に届けてもらうかを決める。入口は solve。"""

import csv
import json
import math
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("倉庫を広げる", "週に受け取る品目を増やす", "外の倉庫に出す")


@dataclass(frozen=True)
class Item:
    """品目。demand は1週間に使う量（箱）、size は1箱の床面積（m²）、order は発注1回の費用（円）、
    holding は1箱を1週間持つ費用（円）。"""

    demand: int
    size: float
    order: float
    holding: float

    def cost(self, cycle):
        """cycle 週おきに発注するときの、1週間の費用（円）。F/T + hdT/2。"""
        return self.order / cycle + self.holding * self.demand * cycle / 2

    def best_cycle(self):
        """倉庫に限りがないときの、最も良い間隔（週、実数）。√(2F/(hd))。"""
        rate = self.holding * self.demand
        return math.sqrt(2 * self.order / rate) if rate else math.inf


@dataclass(frozen=True)
class Data:
    """入力データ。items は名前から Item への対応、floor は倉庫の広さ（m²）、
    receipts は1週間に受け取れる品目の数、cycles は選べる間隔（週）。"""

    items: dict
    floor: float
    receipts: int
    cycles: tuple

    @property
    def weeks(self):
        """計画が一回りする週の数。間隔の最小公倍数。"""
        return math.lcm(*self.cycles)

    def level(self, name, cycle, first, week):
        """品目が、week 週の初め（届いた直後）に占める床面積（m²）。first は最初に届く週。"""
        item = self.items[name]
        return item.size * item.demand * (cycle - (week - first) % cycle)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。value は1週間の費用（円）。plan は品目から
    (間隔, 最初に届く週) への対応。extra は緩めた量、outside は外の倉庫に出す品目。
    """

    status: str
    value: float | None = None
    bound: float | None = None
    plan: dict = field(default_factory=dict)
    extra: float | None = None
    outside: tuple = ()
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
    with open(folder / "items.csv", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        data = Data(
            {
                r["item"]: Item(
                    int(r["demand_box"]),
                    float(r["size_m2"]),
                    float(r["order_yen"]),
                    float(r["holding_yen"]),
                )
                for r in rows
            },
            settings["floor_m2"],
            settings["receipts"],
            tuple(settings["cycles"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、値の形が違います: {error}") from error
    if len(rows) != len(data.items):
        raise ValueError("同じ名前の品目があります")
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
        品目がない、または範囲の外の値がある場合。
    """
    if not data.items:
        raise ValueError("品目は、一つ以上書いてください")
    for name, v in data.items.items():
        if v.demand <= 0 or min(v.size, v.order, v.holding) < 0:
            raise ValueError(f"{name}の使う量は1以上、面積と費用は0以上にしてください")
    if data.floor < 0 or type(data.receipts) is not int or data.receipts < 0:
        raise ValueError("倉庫の広さと、受け取れる品目の数は、0以上にしてください")
    if not data.cycles or any(type(t) is not int or t < 1 for t in data.cycles):
        raise ValueError("間隔は、1以上の整数（週）で、一つ以上書いてください")


def solve(data, shift=True, relax=None, fixed=None, limit_s=20):
    """1週間の費用が最小の、間隔と届く週の組を求める。

    Parameters
    ----------
    data : Data
        入力。
    shift : bool
        True なら、届く週のずれを考えて、週ごとに広さを確かめる。False なら教材と同じく、
        全品目が同時に届いたときの広さで確かめる。
    relax : str, optional
        緩める条件。RELAX のどれか。指定すると、費用ではなく、緩める量を最小にする。
    fixed : dict, optional
        間隔を決めておくとき、品目から間隔への対応。
    limit_s : float
        求解の制限時間（秒）。

    Returns
    -------
    Result
        求解の結果。
    """
    weeks = range(data.weeks)
    with gp.Model(env=environment()) as model:
        model.Params.TimeLimit = limit_s
        model.Params.MIPGap = 1e-4
        more = model.addVar(vtype=GRB.INTEGER if relax == RELAX[1] else GRB.CONTINUOUS)
        if not relax:
            more.UB = 0
        z, out = {}, {}
        for i in data.items:
            for t in data.cycles:
                for first in range(t):
                    allowed = fixed is None or fixed[i] == t
                    z[i, t, first] = model.addVar(vtype=GRB.BINARY, ub=int(allowed))
            out[i] = model.addVar(vtype=GRB.BINARY, ub=int(relax == RELAX[2]))
            picked = (z[i, t, first] for t in data.cycles for first in range(t))
            model.addConstr(gp.quicksum(picked) + out[i] == 1)
        floor = data.floor + (more if relax == RELAX[0] else 0)
        if not shift:
            # 届いた直後の量は size × demand × 間隔。全品目が同じ週に届くとみなす。
            model.addConstr(
                gp.quicksum(data.level(i, t, 0, 0) * v for (i, t, _), v in z.items()) <= floor
            )
        for week in weeks:
            if shift:
                model.addConstr(
                    gp.quicksum(data.level(i, t, f, week) * v for (i, t, f), v in z.items())
                    <= floor
                )
            arrivals = gp.quicksum(v for (_, t, f), v in z.items() if week % t == f)
            model.addConstr(arrivals <= data.receipts + (more if relax == RELAX[1] else 0))
        if relax == RELAX[2]:
            goal = gp.quicksum(out.values())
        elif relax:
            goal = more
        else:
            goal = gp.quicksum(data.items[i].cost(t) * v for (i, t, _), v in z.items())
        model.setObjective(goal)
        model.optimize()
        if model.Status == GRB.INFEASIBLE:
            return Result("実行不能", seconds=model.Runtime)
        if not model.SolCount:
            return Result("打切り", seconds=model.Runtime)
        return Result(
            "最適" if model.Status == GRB.OPTIMAL else "打切り",
            model.ObjVal,
            model.ObjBound,
            {i: (t, f) for (i, t, f), v in z.items() if v.X > 0.5},
            model.ObjVal if relax else None,
            tuple(i for i, v in out.items() if v.X > 0.5),
            model.Runtime,
        )


def current_rule(data):
    """全品目を2週おきに、同じ週に届けてもらう、今のやり方。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict
        品目から (間隔, 最初に届く週) への対応。
    """
    return dict.fromkeys(data.items, (2, 0))


def audit(data, plan):
    """計画を、モデルを使わずに、週ごとに在庫を減らしながら確かめる。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        品目から (間隔, 最初に届く週) への対応。

    Returns
    -------
    dict
        order（発注の費用）、holding（保管の費用）、value（合計、円/週）、space（週ごとの床面積の内訳）、
        peak（最大の床面積）、arrivals（週ごとの届く品目）、problems（守れていない要望の一覧）。
    """
    weeks = math.lcm(data.weeks, *(t for t, _ in plan.values()))
    space = [{} for _ in range(weeks)]
    arrivals = [[] for _ in range(weeks)]
    order = holding = 0.0
    problems = [f"{i}の計画がない" for i in data.items if i not in plan]
    for i, (cycle, first) in plan.items():
        item = data.items[i]
        # 最初に届くまでの分は、前の回に届いた残りで足りている。
        stock = item.demand * first
        for week in range(weeks):
            if week % cycle == first:
                stock += item.demand * cycle
                arrivals[week].append(i)
                order += item.order / weeks
            space[week][i] = item.size * stock
            # 週の中では一定の速さで減るので、平均は、初めと終わりの真ん中。
            holding += item.holding * (stock - item.demand / 2) / weeks
            stock -= item.demand
            if stock < 0:
                problems.append(f"{i}が{week + 1}週目に足りない")
    totals = [sum(s.values()) for s in space]
    for week, total in enumerate(totals):
        if total > data.floor + 1e-6:
            problems.append(f"{week + 1}週目に、倉庫に入らない（{total:.1f} m²）")
        if len(arrivals[week]) > data.receipts:
            problems.append(f"{week + 1}週目に、{len(arrivals[week])}品目が届く")
    return {
        "order": order,
        "holding": holding,
        "value": order + holding,
        "space": space,
        "peak": max(totals, default=0.0),
        "arrivals": arrivals,
        "problems": problems,
    }
