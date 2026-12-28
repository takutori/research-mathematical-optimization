"""倉庫をどこに置き、どの得意先へ、どこから届けるかを決める。入口は solve。"""

import csv
import json
import math
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("距離の上限を延ばす", "倉庫を広げる", "納品を分ける", "外部に頼む")
# 直線距離から、道のりを見積もる倍率。
DETOUR = 1.3


@dataclass(frozen=True)
class Customer:
    """得意先。lat と lon は緯度と経度（度）、demand は1か月の量（トン）。"""

    lat: float
    lon: float
    demand: int


@dataclass(frozen=True)
class Site:
    """倉庫の候補地。fixed は1か月の固定費（円）、capacity は1か月の上限（トン）。"""

    lat: float
    lon: float
    fixed: int
    capacity: int
    now: bool = False


@dataclass(frozen=True)
class Data:
    """入力データ。

    customers と sites は名前から Customer と Site への対応。rate は1トンを1 km運ぶ費用（円）、
    limit_km は倉庫から得意先までの道のりの上限。
    """

    customers: dict
    sites: dict
    rate: float
    limit_km: float

    def distance(self, i, j):
        """候補地 j から得意先 i までの道のり（km）を見積もる。"""
        return road_km(self.customers[i], self.sites[j])

    def freight(self, i, j):
        """得意先 i の全量を、候補地 j から届ける1か月の費用（円）を返す。"""
        return self.rate * self.customers[i].demand * self.distance(i, j)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。value は1か月の費用（円）、bound はその下界。
    opened は置く倉庫、share は (得意先, 倉庫) から、届ける割合への対応。
    extra は緩めた場所と量の一覧。
    """

    status: str
    value: float | None = None
    bound: float | None = None
    opened: tuple = ()
    share: dict = field(default_factory=dict)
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


def road_km(a, b):
    """2点の間の道のり（km）を、直線距離の1.3倍で見積もる。

    Parameters
    ----------
    a, b : Customer or Site
        緯度と経度を持つ点。

    Returns
    -------
    float
        道のり（km）。小数第1位に丸める。
    """
    p, q = math.radians(a.lat), math.radians(b.lat)
    dp, dl = q - p, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(dl / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)) * DETOUR, 1)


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

    customers, sites = table("customers.csv"), table("sites.csv")
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        data = Data(
            {
                r["customer"]: Customer(float(r["lat"]), float(r["lon"]), int(r["demand_t"]))
                for r in customers
            },
            {
                r["site"]: Site(
                    float(r["lat"]),
                    float(r["lon"]),
                    int(r["fixed_yen"]),
                    int(r["capacity_t"]),
                    {"0": False, "1": True}[r["now"]],
                )
                for r in sites
            },
            settings["rate_yen_per_t_km"],
            settings["limit_km"],
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、値の形が違います: {error}") from error
    if (len(customers), len(sites)) != (len(data.customers), len(data.sites)):
        raise ValueError("同じ名前の得意先か候補地があります")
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
        得意先か候補地がない、または範囲の外の値がある場合。
    """
    if not data.customers or not data.sites:
        raise ValueError("得意先と候補地は、一つ以上書いてください")
    for i, c in data.customers.items():
        if type(c.demand) is not int or c.demand <= 0:
            raise ValueError(f"{i}の量は、1以上の整数（トン）にしてください")
    for j, s in data.sites.items():
        if s.fixed < 0 or s.capacity < 0:
            raise ValueError(f"{j}の固定費と上限は、0以上にしてください")
    for value in (data.rate, data.limit_km):
        if not 0 <= value < float("inf"):
            raise ValueError("運賃と距離の上限は、0以上の数にしてください")


def solve(
    data, relax=None, count=None, split=False, opened=None, strong=True, relaxed=False, limit_s=30
):
    """固定費と運賃の合計が最小の、倉庫の置き方と届け方を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。指定すると、費用ではなく、緩める量を最小にする。
    count : int, optional
        倉庫の数。指定しなければ、費用が最小になる数を選ぶ。
    split : bool
        True なら、一つの得意先へ、複数の倉庫から分けて届けてよい。
    opened : collection of str, optional
        置く倉庫を決めておくとき、その名前。
    strong : bool
        False なら、「置いた倉庫からだけ届ける」を、上限の式だけで表す。
    relaxed : bool
        True なら整数の条件を外し、下界だけを求める。
    limit_s : float
        求解の制限時間（秒）。

    Returns
    -------
    Result
        求解の結果。
    """
    far, wide, cut, out = (relax == name for name in RELAX)
    binary = GRB.CONTINUOUS if relaxed else GRB.BINARY
    with gp.Model(env=environment()) as model:
        model.Params.TimeLimit = limit_s
        model.Params.MIPGap = 1e-6
        y = {j: model.addVar(ub=1, vtype=binary) for j in data.sites}
        if opened is not None:
            for j in data.sites:
                y[j].LB = y[j].UB = int(j in opened)
        pairs = [
            (i, j)
            for i in data.customers
            for j in data.sites
            if far or data.distance(i, j) <= data.limit_km
        ]
        kind = GRB.CONTINUOUS if split or cut or relaxed else GRB.BINARY
        z = {pair: model.addVar(ub=1, vtype=kind) for pair in pairs}
        extra = {}
        for i, c in data.customers.items():
            missing = 0
            if out:
                missing = model.addVar(vtype=GRB.BINARY)
                extra[i] = c.demand * missing
            model.addConstr(gp.quicksum(z[i, j] for j in data.sites if (i, j) in z) == 1 - missing)
        for j, s in data.sites.items():
            load = gp.quicksum(
                c.demand * z[i, j] for i, c in data.customers.items() if (i, j) in z
            )
            more = 0
            if wide:
                more = extra[j] = model.addVar(vtype=GRB.INTEGER)
                model.addConstr(more <= sum(c.demand for c in data.customers.values()) * y[j])
            model.addConstr(load <= s.capacity * y[j] + more)
        if strong:
            for (_, j), v in z.items():
                model.addConstr(v <= y[j])
        if count is not None:
            model.addConstr(gp.quicksum(y.values()) == count)
        if far:
            longest = extra["道のり"] = model.addVar()
            for (i, j), v in z.items():
                model.addConstr(data.distance(i, j) * v - data.limit_km <= longest)
        if cut:
            for i in data.customers:
                parts = extra[i] = model.addVar(vtype=GRB.BINARY)
                used = []
                for j in data.sites:
                    if (i, j) in z:
                        used.append(model.addVar(vtype=GRB.BINARY))
                        model.addConstr(z[i, j] <= used[-1])
                model.addConstr(gp.quicksum(used) <= 1 + len(data.sites) * parts)
        if relax:
            goal = gp.quicksum(extra.values())
        else:
            goal = gp.quicksum(s.fixed * y[j] for j, s in data.sites.items())
            goal += gp.quicksum(data.freight(i, j) * v for (i, j), v in z.items())
        model.setObjective(goal)
        model.optimize()
        if model.Status == GRB.INFEASIBLE:
            return Result("実行不能", seconds=model.Runtime)
        if not model.SolCount:
            return Result("打切り", seconds=model.Runtime)
        amounts = [
            (name, v.X if isinstance(v, gp.Var) else v.getValue()) for name, v in extra.items()
        ]
        return Result(
            "最適" if model.Status == GRB.OPTIMAL else "打切り",
            model.ObjVal,
            model.ObjVal if relaxed else model.ObjBound,
            tuple(j for j, v in y.items() if v.X > 0.5),
            {
                pair: v.X if kind == GRB.CONTINUOUS else 1
                for pair, v in z.items()
                if v.X > (1e-6 if kind == GRB.CONTINUOUS else 0.5)
            },
            [(name, math.ceil(v - 1e-6)) for name, v in amounts if v > 1e-6],
            model.Runtime,
        )


def current_rule(data):
    """今の倉庫のまま、量の多い得意先から順に、空きのある一番近い倉庫へ割り当てる。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple
        今の倉庫と、(得意先, 倉庫) から割合への対応。空きがなければ、一番近い倉庫へ入れる。
    """
    opened = tuple(j for j, s in data.sites.items() if s.now)
    room = {j: data.sites[j].capacity for j in opened}
    share = {}
    for i in sorted(data.customers, key=lambda i: -data.customers[i].demand):
        need = data.customers[i].demand
        near = sorted(opened, key=lambda j: data.distance(i, j))
        j = next((j for j in near if room[j] >= need), near[0])
        room[j] -= need
        share[i, j] = 1
    return opened, share


def audit(data, opened, share, split=False):
    """倉庫と届け方を、モデルを使わずに要望と照らし合わせる。

    Parameters
    ----------
    data : Data
        入力。
    opened : collection of str
        置く倉庫。
    share : dict
        (得意先, 倉庫) から、届ける割合への対応。
    split : bool
        納品を分けてよいか。

    Returns
    -------
    dict
        fixed（固定費）、freight（運賃）、value（合計、円）、load（倉庫ごとの量、トン）、
        problems（守れていない要望の一覧）。
    """
    load, got, sources, problems = Counter(), Counter(), Counter(), []
    for (i, j), part in share.items():
        load[j] += part * data.customers[i].demand
        got[i] += part
        sources[i] += 1
        if j not in opened:
            problems.append(f"{i}へ、置いていない{j}から届けている")
        if data.distance(i, j) > data.limit_km:
            problems.append(f"{j}から{i}まで{data.distance(i, j):g} km")
    for i in data.customers:
        if abs(got[i] - 1) > 1e-5:
            problems.append(f"{i}に届く割合が{got[i]:.3f}")
        if sources[i] > 1 and not split:
            problems.append(f"{i}へ、{sources[i]}か所から届けている")
    for j in opened:
        if load[j] > data.sites[j].capacity + 1e-3:
            problems.append(f"{j}が{load[j]:g}トンで、上限を超える")
    fixed = sum(data.sites[j].fixed for j in opened)
    freight = sum(part * data.freight(i, j) for (i, j), part in share.items())
    return {
        "fixed": fixed,
        "freight": freight,
        "value": fixed + freight,
        "load": {j: load[j] for j in opened},
        "problems": problems,
    }
