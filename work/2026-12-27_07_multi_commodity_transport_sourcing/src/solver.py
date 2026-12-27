"""製品ごとの生産工場と配送先を、固定費付きの多品種輸送問題として Gurobi で解く。

量の単位はパレット、時間は分、費用は円。
"""

import csv
import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("残業で能力を増やす", "最低ロットを下げる", "残業と最低ロットを組み合わせる", "出荷を見送る")


@dataclass(frozen=True)
class Data:
    """入力データ。

    demand は (地域, 製品) から量、freight は (工場, 地域) から1枚の運賃、capacity は工場から
    使える時間への対応。lines は (工場, 製品) から (1枚の分, 切替の分, 切替の費用,
    最低ロット) への対応で、作れない組は持たない。
    """

    demand: dict
    freight: dict
    lines: dict
    capacity: dict

    @property
    def regions(self):
        """地域を入力の順に返す。"""
        return list(dict.fromkeys(i for i, _ in self.demand))

    @property
    def products(self):
        """製品を入力の順に返す。"""
        return list(dict.fromkeys(k for _, k in self.demand))


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。ship は (地域, 工場, 製品) から量への対応。
    extra は緩めた場所から量への対応。bound は目的関数の下界。
    """

    status: str
    cost_yen: float | None = None
    bound: float | None = None
    ship: dict = field(default_factory=dict)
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

    demand, freight, lines = table("demand.csv"), table("freight.csv"), table("lines.csv")
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    columns = ("minutes_per_pallet", "setup_minutes", "setup_yen", "min_pallets")
    try:
        data = Data(
            demand={(r["region"], r["product"]): int(r["pallets"]) for r in demand},
            freight={(r["plant"], r["region"]): int(r["yen_per_pallet"]) for r in freight},
            lines={(r["plant"], r["product"]): tuple(int(r[c]) for c in columns) for r in lines},
            capacity=settings["capacity_minutes"],
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、整数でない値があります: {error}") from error
    if [len(t) for t in (demand, freight, lines)] != [
        len(t) for t in (data.demand, data.freight, data.lines)
    ]:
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
        負の値、組合せの不足、知らない工場や製品、作れる工場のない製品がある場合。
    """
    if not data.demand or not data.capacity:
        raise ValueError("需要か工場がありません")
    regions, products = data.regions, data.products
    if len(data.demand) != len(regions) * len(products):
        raise ValueError("demand.csv に、地域と製品の組の不足があります")
    if set(data.freight) != {(j, i) for j in data.capacity for i in regions}:
        raise ValueError("freight.csv の工場と地域の組に過不足があります")
    if any(j not in data.capacity or k not in products for j, k in data.lines):
        raise ValueError("lines.csv に知らない工場か製品があります")
    values = [*data.demand.values(), *data.freight.values(), *data.capacity.values()]
    values += [v for line in data.lines.values() for v in line]
    if min(values) < 0 or any(line[0] < 1 for line in data.lines.values()):
        raise ValueError("量・費用・時間は0以上、1枚を作る時間は1分以上にしてください")
    lost = {k for (_, k), d in data.demand.items() if d} - {k for _, k in data.lines}
    if lost:
        raise ValueError(f"作れる工場のない製品があります: {sorted(lost)}")


def build_model(data, relax=None, linear=False):
    """固定費と最低ロットの付いた多品種輸送問題のモデルを作る。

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
        モデル、変数の対応（x, y, extra）、費用の式。extra は名前から変数への対応。
    """
    model = gp.Model(env=environment())
    whole, binary = (GRB.CONTINUOUS,) * 2 if linear else (GRB.INTEGER, GRB.BINARY)
    lines, total = data.lines, {k: 0 for k in data.products}
    for (_, k), d in data.demand.items():
        total[k] += d
    keys = [(i, j, k) for j, k in lines for i in data.regions if data.demand[i, k]]
    x = model.addVars(keys, vtype=whole, name="x")
    y = model.addVars(list(lines), vtype=binary, ub=1, name="y")
    overtime, lower, refuse = {}, {}, {}
    if relax in ("残業で能力を増やす", "残業と最低ロットを組み合わせる"):
        overtime = model.addVars(list(data.capacity), vtype=whole, name="overtime")
    if relax in ("最低ロットを下げる", "残業と最低ロットを組み合わせる"):
        lower = model.addVars(list(lines), vtype=whole, name="lower")
    if relax == "出荷を見送る":
        refuse = model.addVars(list(data.demand), vtype=whole, name="refuse")
    for (i, k), d in data.demand.items():
        cut = refuse[i, k] if refuse else 0
        model.addConstr(x.sum(i, "*", k) == d - cut, f"demand_{i}_{k}")
        if refuse:
            model.addConstr(cut <= d)
    for (j, k), (minutes, _, _, least) in lines.items():
        made = x.sum("*", j, k)
        room = min(total[k], data.capacity[j] // minutes) if not overtime else total[k]
        model.addConstr(made <= room * y[j, k], f"open_{j}_{k}")
        cut = lower[j, k] if lower else 0
        model.addConstr(made >= least * y[j, k] - cut, f"least_{j}_{k}")
        for i in data.regions:
            if (i, j, k) in x:
                model.addConstr(x[i, j, k] <= data.demand[i, k] * y[j, k], f"strong_{i}_{j}_{k}")
    for j, limit in data.capacity.items():
        used = gp.quicksum(
            lines[p, k][0] * x.sum("*", p, k) + lines[p, k][1] * y[p, k]
            for p, k in lines
            if p == j
        )
        model.addConstr(used <= limit + (overtime[j] if overtime else 0), f"time_{j}")
    cost = gp.quicksum(data.freight[j, i] * v for (i, j, _), v in x.items()) + gp.quicksum(
        lines[key][2] * v for key, v in y.items()
    )
    model.setObjective(cost)
    extra = {f"{j}の残業（分）": v for j, v in overtime.items()}
    extra |= {f"{j}の{k}の最低ロット（枚）": v for (j, k), v in lower.items()}
    extra |= {f"{i}の{k}（枚）": v for (i, k), v in refuse.items()}
    return model, (x, y, extra), cost


def solve(data, relax=None, linear=False, time_limit_s=20):
    """費用が最小の生産と配送の分担を求める。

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

    Notes
    -----
    残業と最低ロットを組み合わせるときは、1分と1枚を同じ重みで足す。
    """
    check(data)
    model, (x, _, extra), cost = build_model(data, relax, linear)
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
            return Result(status, bound=None, seconds=seconds)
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

    ship = {key: value(v) for key, v in x.items() if v.X > 1e-6}
    return Result(
        status,
        model.ObjVal if linear else audit(data, ship)["cost_yen"],
        model.ObjVal if linear else model.ObjBound,
        ship,
        {name: value(v) for name, v in extra.items() if v.X > 1e-6},
        seconds,
    )


def audit(data, ship):
    """分担が要望を守るかを、モデルを使わずに入力から検算する。

    Parameters
    ----------
    data : Data
        入力。
    ship : dict
        (地域, 工場, 製品) から量への対応。

    Returns
    -------
    dict
        費用、工場と製品ごとの生産量 made、工場ごとの時間 minutes、届かない量 missing、
        違反 problems。
    """
    problems, made, arrived, cost = [], {}, dict.fromkeys(data.demand, 0), 0
    if any(v < 0 or v != int(v) for v in ship.values()):
        problems.append("負の量か、整数でない量がある")
    for (i, j, k), v in ship.items():
        if v:
            made[j, k] = made.get((j, k), 0) + v
            arrived[i, k] += v
            cost += data.freight[j, i] * v
    minutes = dict.fromkeys(data.capacity, 0)
    for (j, k), v in made.items():
        if (j, k) not in data.lines:
            problems.append(f"{j}では{k}を作れない")
            continue
        each, setup, yen, least = data.lines[j, k]
        minutes[j] += each * v + setup
        cost += yen
        if v < least:
            problems.append(f"{j}の{k}: 最低ロットを下回る")
    problems += [f"{j}: 時間を超える" for j, used in minutes.items() if used > data.capacity[j]]
    missing = {key: d - arrived[key] for key, d in data.demand.items() if arrived[key] != d}
    return {
        "cost_yen": cost,
        "made": made,
        "minutes": minutes,
        "missing": missing,
        "problems": problems,
    }


if __name__ == "__main__":
    found = solve(read_data())
    print(found.status, found.cost_yen, "円", audit(read_data(), found.ship)["made"])
