"""定尺の鉄筋から注文の長さを切り出す、切り方と回数を決める。入口は solve。"""

import csv
import json
import math
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
TOLERANCE = 1e-6


@dataclass(frozen=True)
class Order:
    """注文。length は長さ w_i（mm）、count は本数 q_i。"""

    name: str
    length: int
    count: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    stock は定尺の長さ b（mm）、kerf は1回切るごとに削れる切りしろ s（mm）、
    max_pieces は1本から取ってよい本数 N、available は定尺の在庫 U（本）。
    """

    orders: tuple
    stock: int
    kerf: int
    max_pieces: int
    available: int


@dataclass(frozen=True)
class Result:
    """求解の結果。

    plan は (切り方, 回数) の並び。切り方は注文ごとの本数の組で、余分は取らない。
    bars は使う定尺の本数。value は最小にした値で、ふつうは bars、solve で defer=True の
    ときは先に送る本数の合計。relaxed は線形緩和の値、bound はその切り上げ（下界）。
    history は反復ごとの (主問題の値, 下界, 一番得な切り方の価値, 切り方の数)。
    """

    plan: tuple
    bars: int
    relaxed: float
    bound: int
    value: int
    history: tuple
    patterns: tuple
    seconds: float

    @property
    def gap(self):
        """見つけた値と下界の差。0なら最適と証明できている。"""
        return self.value - self.bound


def check(data):
    """入力の範囲を確かめる。

    Raises
    ------
    ValueError
        注文がない、名前や長さの重複、正でない値、定尺から取れない長さがあるとき。
    """
    if not data.orders:
        raise ValueError("注文がありません")
    if len({o.name for o in data.orders}) != len(data.orders):
        raise ValueError("注文の名前が重複しています")
    if len({o.length for o in data.orders}) != len(data.orders):
        raise ValueError("同じ長さの注文は、1行にまとめてください")
    if any(o.length <= 0 or o.count <= 0 for o in data.orders):
        raise ValueError("長さと本数は正の整数にしてください")
    if data.stock <= 0 or data.kerf < 0 or data.max_pieces < 1 or data.available < 0:
        raise ValueError("定尺、切りしろ、本数の上限、在庫を確かめてください")
    long = [o.name for o in data.orders if o.length > data.stock]
    if long:
        raise ValueError(f"定尺{data.stock}mmより長い注文があります：{'、'.join(long)}")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        orders.csv と settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """
    with (folder / "orders.csv").open(encoding="utf-8-sig", newline="") as f:
        orders = tuple(
            Order(r["name"], int(r["length_mm"]), int(r["count"])) for r in csv.DictReader(f)
        )
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    data = Data(orders, s["stock_mm"], s["kerf_mm"], s["max_pieces"], s["available_bars"])
    check(data)
    return data


def used(data, pattern):
    """切り方が使う長さ（mm）。n 本取るには、間を n-1 回切る。"""
    pieces = sum(pattern)
    length = sum(o.length * t for o, t in zip(data.orders, pattern, strict=True))
    return length + data.kerf * max(pieces - 1, 0)


def fits(data, pattern):
    """切り方が、長さと本数の上限を守っているか。"""
    return used(data, pattern) <= data.stock and sum(pattern) <= data.max_pieces


def every_pattern(data, limit=None):
    """空でない切り方を、すべて書き出す。

    Parameters
    ----------
    data : Data
        入力。
    limit : int, optional
        これを超えたら、書き出しをやめて None を返す。

    Returns
    -------
    list of tuple or None
        注文ごとの本数の組。
    """
    size, found = len(data.orders), []

    def extend(i, chosen, room, pieces):
        if i == size:
            if pieces < data.max_pieces:
                found.append(tuple(chosen))
            return limit is None or len(found) <= limit
        step = data.orders[i].length + data.kerf
        most = min(room // step, pieces, data.orders[i].count)
        return all(
            extend(i + 1, [*chosen, t], room - t * step, pieces - t) for t in range(most, -1, -1)
        )

    # n 本で n-1 回切るので、定尺を切りしろ1回分長くみて、1本ごとに切りしろを足すのと同じ。
    complete = extend(0, [], data.stock + data.kerf, data.max_pieces)
    return found if complete else None


def first_fit(data):
    """今のやり方。長い注文から1本ずつ、入る最初の定尺に入れる（FFD）。

    Returns
    -------
    list of tuple
        定尺1本ごとの切り方。
    """
    size, bars, rooms = len(data.orders), [], []
    for i in sorted(range(size), key=lambda i: -data.orders[i].length):
        left, step = data.orders[i].count, data.orders[i].length + data.kerf
        # 同じ長さは、前の定尺から順に入るだけ入れても、1本ずつ入れるのと同じ結果になる。
        k = 0
        while left:
            if k == len(bars):
                bars.append([0] * size)
                rooms.append((data.stock + data.kerf, data.max_pieces))
            length, pieces = rooms[k]
            t = min(left, length // step, pieces)
            bars[k][i] = t
            rooms[k] = (length - t * step, pieces - t)
            left, k = left - t, k + 1
    return [tuple(bar) for bar in bars]


def trim(data, plan):
    """余分に取れる分を切り方から除き、注文ちょうどの本数にする。

    Parameters
    ----------
    data : Data
        入力。
    plan : iterable of tuple
        (切り方, 回数) の並び。

    Returns
    -------
    tuple
        (切り方, 回数) の並び。回数の多い順。
    """
    bars = [list(pattern) for pattern, times in plan for _ in range(times)]
    for i, order in enumerate(data.orders):
        extra = sum(bar[i] for bar in bars) - order.count
        for bar in reversed(bars):
            cut = max(min(bar[i], extra), 0)
            bar[i] -= cut
            extra -= cut
    counts = Counter(tuple(bar) for bar in bars if any(bar))
    return tuple(sorted(counts.items(), key=lambda item: (-item[1], [-t for t in item[0]])))


def choose(data, patterns, env, defer=False, limit_s=20, stop=None):
    """与えた切り方だけを使う整数計画を解く。

    Parameters
    ----------
    data : Data
        入力。
    patterns : sequence of tuple
        使ってよい切り方。
    env : gurobipy.Env
        Gurobi の環境。
    defer : bool
        True なら、定尺を在庫 U 本までとし、先に送る本数を最小にする。
    limit_s : float
        制限時間（秒）。
    stop : int, optional
        下界。この値の解が見つかれば、そこで終える。

    Returns
    -------
    tuple
        ((切り方, 回数) の並び, 目的の値, この切り方の範囲で最適と確定したか)。
    """
    with gp.Model(env=env) as m:
        m.Params.TimeLimit, m.Params.MIPGap, m.Params.MIPGapAbs = limit_s, 0, 0.5
        m.Params.Threads, m.Params.Seed = 4, 1
        if stop is not None:
            m.Params.BestObjStop = stop + 0.1
        x = m.addVars(len(patterns), vtype=GRB.INTEGER, obj=0 if defer else 1)
        u = m.addVars(len(data.orders), vtype=GRB.INTEGER, obj=1, ub=GRB.INFINITY if defer else 0)
        for i, order in enumerate(data.orders):
            made = gp.quicksum(p[i] * x[k] for k, p in enumerate(patterns) if p[i])
            m.addConstr(made + u[i] >= order.count)
        if defer:
            m.addConstr(x.sum() <= data.available)
        m.optimize()
        plan = [(p, round(x[k].X)) for k, p in enumerate(patterns) if x[k].X > 0.5]
        return plan, round(m.ObjVal), m.Status in (GRB.OPTIMAL, GRB.USER_OBJ_LIMIT)


def solve(data, defer=False, limit_s=20):
    """列生成法で切り方を集め、集めた切り方の中で一番良い整数の回数を求める。

    Parameters
    ----------
    data : Data
        入力。
    defer : bool
        False なら、全部の注文を切るのに要る定尺の本数を最小にする（在庫は見ない）。
        True なら、在庫の範囲で切り、間に合わず先に送る本数を最小にする。
    limit_s : float
        最後の整数計画の制限時間（秒）。

    Returns
    -------
    Result
        切り方と回数。bars が bound に等しければ最適。
    """
    check(data)
    started, size = time.perf_counter(), len(data.orders)
    single = [
        tuple(
            min((data.stock + data.kerf) // (o.length + data.kerf), data.max_pieces, o.count)
            if k == i
            else 0
            for k in range(size)
        )
        for i, o in enumerate(data.orders)
    ]
    # 今のやり方の切り方も入れておくので、答えが今より悪くなることはない。
    patterns = list(dict.fromkeys([*single, *first_fit(data)]))
    history = []
    with (
        gp.Env(params={"OutputFlag": 0}) as env,
        gp.Model(env=env) as master,
        gp.Model(env=env) as knapsack,
    ):
        cost = 0 if defer else 1
        need = [master.addLConstr(gp.LinExpr(), GRB.GREATER_EQUAL, o.count) for o in data.orders]
        stock = master.addLConstr(gp.LinExpr(), GRB.LESS_EQUAL, data.available) if defer else None
        if defer:
            for row in need:
                master.addVar(obj=1, column=gp.Column([1], [row]))

        def add(pattern):
            column = gp.Column()
            for t, row in zip(pattern, need, strict=True):
                if t:
                    column.addTerms(t, row)
            if defer:
                column.addTerms(1, stock)
            master.addVar(obj=cost, column=column)

        for pattern in patterns:
            add(pattern)
        knapsack.Params.MIPGap = 0
        y = knapsack.addVars(size, vtype=GRB.INTEGER, ub=[o.count for o in data.orders])
        length = gp.quicksum((o.length + data.kerf) * y[i] for i, o in enumerate(data.orders))
        knapsack.addConstr(length <= data.stock + data.kerf)
        knapsack.addConstr(y.sum() <= data.max_pieces)
        while True:
            master.optimize()
            price = [row.Pi for row in need]
            line = cost - (stock.Pi if defer else 0)
            knapsack.setObjective(gp.quicksum(p * y[i] for i, p in enumerate(price)), GRB.MAXIMIZE)
            knapsack.optimize()
            worth = knapsack.ObjVal
            # 双対変数の値を worth で割ると、どの切り方も価値が1以下になり、下界が得られる。
            floor = master.ObjVal / max(worth, 1) if not defer else None
            history.append((master.ObjVal, floor, worth, len(patterns)))
            pattern = tuple(round(y[i].X) for i in range(size))
            if worth <= line + TOLERANCE or pattern in patterns:
                break
            patterns.append(pattern)
            add(pattern)
        relaxed = master.ObjVal
        bound = math.ceil(relaxed - TOLERANCE)
        plan, value, _ = choose(data, patterns, env, defer, limit_s, bound)
    plan = trim(data, plan)
    bars = sum(times for _, times in plan)
    return Result(
        plan,
        bars,
        relaxed,
        bound,
        value if defer else bars,
        tuple(history),
        tuple(patterns),
        time.perf_counter() - started,
    )


def solve_all_patterns(data, limit=1900, limit_s=60):
    """全部の切り方を書き出して整数計画を解く。小さな例の照合に使う。

    Returns
    -------
    tuple or None
        (最小の本数, 確定したか)。切り方が limit 個を超えるなら None。
    """
    patterns = every_pattern(data, limit)
    if patterns is None:
        return None
    with gp.Env(params={"OutputFlag": 0}) as env:
        _, value, proved = choose(data, patterns, env, limit_s=limit_s)
    return value, proved


def audit(data, plan, bars, short=0):
    """計画が要望を守っているかを、求解のモデルを使わずに調べる。

    Parameters
    ----------
    data : Data
        入力。
    plan : iterable of tuple
        (切り方, 回数) の並び。
    bars : int
        報告された本数。
    short : int
        先に送ると報告された本数。

    Returns
    -------
    list of str
        違反。なければ空。
    """
    plan, problems = list(plan), []
    if any(not fits(data, p) for p, _ in plan):
        problems.append("長さか本数の上限を超える切り方がある")
    if sum(times for _, times in plan) != bars:
        problems.append("定尺の本数が合わない")
    made = [sum(p[i] * times for p, times in plan) for i in range(len(data.orders))]
    if any(n > o.count for n, o in zip(made, data.orders, strict=True)):
        problems.append("余分に切っている")
    if sum(o.count - n for n, o in zip(made, data.orders, strict=True)) != short:
        problems.append("注文の本数に足りない")
    return problems
