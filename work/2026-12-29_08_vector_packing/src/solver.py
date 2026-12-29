"""どの荷物をどの車に載せるかを決める。重さ・体積・パレットを別々に守る。入口は solve。"""

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("重さ", "体積", "パレット")
UNITS = ("kg", "m³", "枚")
# 体積は0.1m³を1とする整数で持つ。小数の足し算の誤差で、上限ちょうどの判定を誤らないため。
SCALES = (1, 10, 1)
SYMMETRY = ("荷物の順", "使う順", "なし")


@dataclass(frozen=True)
class Item:
    """荷物。amounts は種類ごとの量 w_i^k（kg、0.1m³、枚の順の整数）。"""

    name: str
    amounts: tuple


@dataclass(frozen=True)
class Vehicle:
    """車種。limits は種類ごとの上限 B^k、cost は1台の費用（円）、count は使える台数。"""

    name: str
    limits: tuple
    cost: int
    count: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    fill は、荷台の体積のうち使えるとみなす割合（%）。隙間なくは積めないため、
    体積の上限にだけ掛ける。
    """

    items: tuple
    vehicles: tuple
    fill: int = 100

    def limit(self, vehicle):
        """車種の、種類ごとの実際の上限。体積は fill を掛けて0.1m³単位に切り捨てる。"""
        weight, volume, pallets = vehicle.limits
        return (weight, volume * self.fill // 100, pallets)

    def fleet(self):
        """1台ずつ並べた車。同じ車種は続けて並ぶ。"""
        return [v for v in self.vehicles for _ in range(v.count)]


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。loads は (車種, 載せる荷物の番号の組) の並び、
    left は積み残す荷物の番号、cost は費用（円）、bound は費用の下界、seconds は求解の時間（秒）。
    nodes は分枝限定法で調べた節点の数。
    """

    status: str
    loads: tuple = ()
    left: tuple = ()
    cost: int | None = None
    bound: float | None = None
    seconds: float = 0.0
    nodes: int = 0


def amount_text(kind, value):
    """整数で持っている量を、単位の付いた文字にする。"""
    if SCALES[kind] == 1:
        return f"{value:,}{UNITS[kind]}"
    return f"{value / SCALES[kind]:,.1f}{UNITS[kind]}"


def check(data):
    """入力の範囲を確かめる。

    Raises
    ------
    ValueError
        荷物や車がない、名前の重複、負の量、正でない上限などがあるとき。
    """
    if not data.items or not data.vehicles:
        raise ValueError("荷物か車がありません")
    for names, label in ((data.items, "荷物"), (data.vehicles, "車種")):
        if len({n.name for n in names}) != len(names):
            raise ValueError(f"{label}の名前が重複しています")
    for item in data.items:
        if len(item.amounts) != len(KINDS) or min(item.amounts) < 0:
            raise ValueError(f"{item.name}：重さ、体積、パレットは0以上にしてください")
    for v in data.vehicles:
        if len(v.limits) != len(KINDS) or min(v.limits) <= 0 or v.cost < 0 or v.count < 0:
            raise ValueError(f"{v.name}：上限、費用、台数を確かめてください")
    if not 0 < data.fill <= 100:
        raise ValueError("体積の使える割合は、1から100の%にしてください")


def tenths(text):
    """m³の文字を、0.1m³単位の整数にする。"""
    value = round(float(text) * SCALES[1])
    if abs(value - float(text) * SCALES[1]) > 1e-6:
        raise ValueError(f"体積は0.1m³単位で書いてください：{text}")
    return value


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        consignments.csv、vehicles.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """

    def amounts(row):
        return (int(row["weight_kg"]), tenths(row["volume_m3"]), int(row["pallets"]))

    with (folder / "consignments.csv").open(encoding="utf-8-sig", newline="") as f:
        items = tuple(Item(r["name"], amounts(r)) for r in csv.DictReader(f))
    with (folder / "vehicles.csv").open(encoding="utf-8-sig", newline="") as f:
        vehicles = tuple(
            Vehicle(r["name"], amounts(r), int(r["cost_yen"]), int(r["available"]))
            for r in csv.DictReader(f)
        )
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    data = Data(items, vehicles, settings["fill_percent"])
    check(data)
    return data


def total(data, chosen):
    """荷物の番号の組について、種類ごとに別々に足した量。"""
    return tuple(sum(data.items[i].amounts[k] for i in chosen) for k in range(len(KINDS)))


def fits(data, vehicle, chosen, kinds=(0, 1, 2)):
    """荷物の組が、どの種類の上限も超えずに載るか。"""
    limit, amounts = data.limit(vehicle), total(data, chosen)
    return all(amounts[k] <= limit[k] for k in kinds)


def solve(
    data,
    leave=False,
    kinds=(0, 1, 2),
    symmetry="荷物の順",
    limit_s=30,
    continuous=False,
    plain=False,
):
    """費用が最小の載せ方を求める。

    Parameters
    ----------
    data : Data
        入力。
    leave : bool
        False なら、全部の荷物を載せる。載せきれなければ 実行不能 を返す。
        True なら、積み残す件数を最小にし、その中で費用を最小にする。
    kinds : sequence of int
        守る上限の種類。一部だけにすると、ほかの種類を無視した計画になる（比較用）。
    symmetry : str
        SYMMETRY のどれか。同じ車種の車を入れ替えただけの解を、どう減らすか。
    limit_s : float
        求解1回あたりの制限時間（秒）。
    continuous : bool
        True なら、整数の条件を外した費用の下界だけを求める。
    plain : bool
        True なら、Gurobi の前処理、切除平面、対称性の検出、近似解法を切る。
        式そのものの効き目を調べるときに使う。

    Returns
    -------
    Result
        載せ方。
    """
    check(data)
    if symmetry not in SYMMETRY:
        raise ValueError(f"symmetry は {SYMMETRY} のどれかにしてください")
    fleet, n = data.fleet(), len(data.items)
    if not fleet:
        return Result("最適", left=tuple(range(n)), cost=0) if leave else Result("実行不能")
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.TimeLimit, m.Params.MIPGap = limit_s, 0
        m.Params.Threads, m.Params.Seed = 4, 1
        if plain:
            m.Params.Presolve = m.Params.Cuts = m.Params.Symmetry = m.Params.Heuristics = 0
        kind = GRB.CONTINUOUS if continuous else GRB.BINARY
        cars = range(len(fleet))
        # 1つだけでも載らない組は、変数を作らない。
        x = m.addVars(
            [(i, j) for i in range(n) for j in cars if fits(data, fleet[j], (i,), kinds)],
            ub=1,
            vtype=kind,
        )
        y = m.addVars(cars, ub=1, vtype=kind)
        z = m.addVars(n, ub=1 if leave else 0, vtype=kind)
        m.addConstrs(x.sum(i, "*") + z[i] == 1 for i in range(n))
        for j in cars:
            limit = data.limit(fleet[j])
            for k in kinds:
                load = gp.quicksum(
                    data.items[i].amounts[k] * x[i, j] for i in range(n) if (i, j) in x
                )
                m.addConstr(load <= limit[k] * y[j])
        m.addConstrs(x[i, j] <= y[j] for i, j in x)
        for j in cars[1:]:
            if fleet[j] is not fleet[j - 1] or symmetry == "なし":
                continue
            m.addConstr(y[j] <= y[j - 1])
            if symmetry == "荷物の順":
                # 同じ車種では、載っている荷物の一番小さい番号が、車の順に大きくなる。
                for i in range(n):
                    if (i, j) in x:
                        before = gp.quicksum(x[h, j - 1] for h in range(i) if (h, j - 1) in x)
                        m.addConstr(x[i, j] <= before)
        seconds, nodes = 0.0, 0
        if leave:
            m.setObjective(z.sum())
            m.Params.MIPGapAbs = 0.99
            m.optimize()
            seconds, nodes = m.Runtime, int(m.NodeCount)
            if m.Status != GRB.OPTIMAL:
                return Result("未確定", seconds=seconds, nodes=nodes)
            m.addConstr(z.sum() <= round(m.ObjVal))
        m.setObjective(gp.quicksum(fleet[j].cost * y[j] for j in cars))
        # 費用はどれも unit の倍数なので、下界との差が unit 未満なら最適と言える。
        unit = math.gcd(*(v.cost for v in fleet)) or 1
        m.Params.MIPGapAbs = 0 if continuous else 0.99 * unit
        m.optimize()
        seconds, nodes = seconds + m.Runtime, nodes + int(m.NodeCount)
        if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", seconds=seconds, nodes=nodes)
        if continuous:
            return Result("最適", bound=m.ObjVal, seconds=seconds)
        if not m.SolCount:
            return Result("未確定", bound=m.ObjBound, seconds=seconds, nodes=nodes)
        loads = tuple(
            (fleet[j], tuple(i for i in range(n) if (i, j) in x and x[i, j].X > 0.5)) for j in cars
        )
        loads = tuple(load for load in loads if load[1])
        return Result(
            "最適" if m.Status == GRB.OPTIMAL else "未確定",
            loads,
            tuple(i for i in range(n) if z[i].X > 0.5),
            sum(v.cost for v, _ in loads),
            m.ObjBound,
            seconds,
            nodes,
        )


def by_hand(data):
    """今のやり方。重い荷物から順に、出している車のうち入る最初の車へ載せる。

    どれにも入らなければ、残っている一番大きい（重さの上限が大きい）車を出す。最後に、
    載せた荷物が安い車種に収まるなら、その車種に替える。

    Returns
    -------
    tuple
        ((車種, 荷物の番号の組) の並び, 積み残す荷物の番号)。
    """
    left, loads = [], []
    free = {v.name: v.count for v in data.vehicles}
    big = sorted(data.vehicles, key=lambda v: -v.limits[0])
    for i in sorted(range(len(data.items)), key=lambda i: -data.items[i].amounts[0]):
        for load in loads:
            if fits(data, load[0], [*load[1], i]):
                load[1].append(i)
                break
        else:
            new = next((v for v in big if free[v.name] and fits(data, v, [i])), None)
            if new is None:
                left.append(i)
            else:
                free[new.name] -= 1
                loads.append([new, [i]])
    for load in loads:
        for v in sorted(data.vehicles, key=lambda v: v.cost):
            if v.cost < load[0].cost and free[v.name] and fits(data, v, load[1]):
                free[v.name] -= 1
                free[load[0].name] += 1
                load[0] = v
                break
    return tuple((v, tuple(sorted(chosen))) for v, chosen in loads), tuple(sorted(left))


def audit(data, loads, left=()):
    """載せ方が要望を守っているかを、求解のモデルを使わずに調べる。

    Parameters
    ----------
    data : Data
        入力。
    loads : iterable of tuple
        (車種, 荷物の番号の組) の並び。
    left : iterable of int
        積み残すと報告された荷物。

    Returns
    -------
    list of str
        違反。なければ空。
    """
    problems = []
    for number, (vehicle, chosen) in enumerate(loads, 1):
        limit, amounts = data.limit(vehicle), total(data, chosen)
        for k, name in enumerate(KINDS):
            if amounts[k] > limit[k]:
                over = amount_text(k, amounts[k] - limit[k])
                problems.append(f"{number}台目（{vehicle.name}）の{name}が{over}超える")
    for v in data.vehicles:
        if sum(name.name == v.name for name, _ in loads) > v.count:
            problems.append(f"{v.name}が足りない")
    placed = sorted([i for _, chosen in loads for i in chosen] + list(left))
    if placed != list(range(len(data.items))):
        problems.append("載せ忘れか、二重に載せた荷物がある")
    return problems
