"""どのトラックが、どの届け先に、何枚ずつ運ぶかを決める。1件を何台かに分けてよい。入口は solve。"""

import csv
import json
import math
from collections import Counter
from dataclasses import dataclass, replace
from itertools import combinations, permutations
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("トラックを借りる", "分ける回数を増やしてもらう", "一部を翌日に回す")
SIZE_LIMIT = 2000


@dataclass(frozen=True)
class Customer:
    """届け先。

    x と y は位置（km）、demand は運ぶパレットの枚数、max_visits は1日に荷受けする回数の上限。
    """

    name: str
    x: float
    y: float
    demand: int
    max_visits: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    travel[i][j] は移動時間（分）で、0番が資材センター、k番（k は1以上）が customers[k-1]。
    capacity は積載量（枚）、trucks は台数、max_stops は1台が回る届け先の数の上限、
    min_drop は1回に降ろす最低の枚数。truck_yen は1台を出す費用、minute_yen は移動1分の費用、
    visit_yen は荷受け1回の費用。
    """

    depot: tuple
    customers: tuple
    travel: tuple
    capacity: int
    trucks: int
    max_stops: int
    min_drop: int
    truck_yen: int
    minute_yen: int
    visit_yen: int

    def name(self, i):
        """点の番号から名前を得る。"""
        return self.customers[i - 1].name if i else "資材センター"

    @property
    def ids(self):
        """届け先の点の番号。"""
        return range(1, len(self.customers) + 1)


@dataclass(frozen=True)
class Route:
    """1台の回り方。

    order は回る届け先の番号の並び、travel は移動時間の合計（分）、cost は1台の費用（円、
    トラック・移動・荷受けを含む）。
    """

    order: tuple
    travel: int
    cost: int


@dataclass(frozen=True)
class Truck:
    """1台の仕事。route は回り方、drops は order と同じ順の、降ろす枚数。"""

    route: Route
    drops: tuple


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。trucks は1台ごとの仕事、cost は費用の合計（円）、
    amount は緩めた量、left は翌日に回す枚数（点の番号から枚数）、candidates は書き出した
    ルートの数、bound は整数の条件を外した費用、gap は未確定のときの差、seconds は時間（秒）。
    """

    status: str
    trucks: tuple = ()
    cost: int | None = None
    amount: int | None = None
    left: dict | None = None
    candidates: int = 0
    bound: float | None = None
    gap: float | None = None
    seconds: float = 0.0


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        名前の重複、整数でない枚数、表の大きさの不一致などがあるとき。
    """
    size = len(data.customers) + 1
    if size < 2:
        raise ValueError("届け先がありません")
    if len({c.name for c in data.customers}) != size - 1:
        raise ValueError("届け先の名前が重複しています")
    if len(data.travel) != size or any(len(row) != size for row in data.travel):
        raise ValueError("移動時間の表の大きさが、届け先の数と合いません")
    if any(data.travel[i][j] <= 0 for i in range(size) for j in range(size) if i != j):
        raise ValueError("移動時間は正の数にしてください")
    for c in data.customers:
        if c.demand < 1 or c.demand != int(c.demand) or c.max_visits < 1:
            raise ValueError(f"{c.name}：枚数と荷受けの回数は1以上の整数にしてください")
    if data.capacity < 1 or data.trucks < 0 or data.max_stops < 1:
        raise ValueError("積載量、台数、届け先の数の上限を確かめてください")
    if not 1 <= data.min_drop <= data.capacity:
        raise ValueError("1回に降ろす最低の枚数は、1以上で積載量以下にしてください")
    if min(data.truck_yen, data.minute_yen, data.visit_yen) < 0:
        raise ValueError("費用は0以上にしてください")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        customers.csv、travel.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """
    with (folder / "customers.csv").open(encoding="utf-8-sig", newline="") as f:
        customers = tuple(
            Customer(
                r["name"],
                float(r["x_km"]),
                float(r["y_km"]),
                int(r["demand"]),
                int(r["max_visits"]),
            )
            for r in csv.DictReader(f)
        )
    with (folder / "travel.csv").open(encoding="utf-8-sig", newline="") as f:
        table = {r["from"]: r for r in csv.DictReader(f)}
    names = ["資材センター", *(c.name for c in customers)]
    try:
        travel = tuple(tuple(int(table[a][b]) for b in names) for a in names)
    except KeyError as error:
        raise ValueError(f"移動時間の表に {error} がありません") from error
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    data = Data(tuple(s.pop("depot_km")), customers, travel, **s)
    check(data)
    return data


def distance(data, order):
    """資材センターを出て、順に回って戻るまでの移動時間（分）。"""
    total, here = 0, 0
    for i in (*order, 0):
        total, here = total + data.travel[here][i], i
    return total


def route_of(data, order):
    """回る順から、費用を付けたルートを作る。"""
    travel = distance(data, order)
    visits = data.visit_yen * len(order)
    return Route(tuple(order), travel, data.truck_yen + data.minute_yen * travel + visits)


def list_routes(data):
    """届け先の組ごとに、移動が最も短い順番のルートを1本ずつ書き出す。

    枚数の合計が積載量を超える組も、一部だけ運べばよいので捨てない。
    最低の枚数ずつ降ろすだけで積載量を超える組と、最低の枚数より注文が少ない届け先は除く。
    """
    check(data)
    ids = [i for i in data.ids if data.customers[i - 1].demand >= data.min_drop]
    stops = min(data.max_stops, data.capacity // data.min_drop, len(ids))
    routes = []
    for size in range(1, stops + 1):
        for group in combinations(ids, size):
            best = min(permutations(group), key=lambda order: (distance(data, order), order))
            routes.append(route_of(data, best))
    return routes


def share(data, route, count, amounts):
    """同じルートを走る count 台に、届け先ごとの枚数を分ける。

    まず全部の台に最低の枚数を配り、残りを1台目から順に、積めるだけ積む。

    Parameters
    ----------
    data : Data
        入力。
    route : Route
        回り方。
    count : int
        台数。
    amounts : sequence of int
        route.order と同じ順の、count 台で降ろす枚数の合計。

    Returns
    -------
    list of Truck
        1台ごとの仕事。
    """
    rest = [n - data.min_drop * count for n in amounts]
    trucks = []
    for _ in range(count):
        room, drops = data.capacity - data.min_drop * len(amounts), []
        for k in range(len(amounts)):
            more = min(room, rest[k])
            rest[k], room = rest[k] - more, room - more
            drops.append(data.min_drop + more)
        trucks.append(Truck(route, tuple(drops)))
    assert not any(rest)
    return trucks


def solve(data, relax=None, limit_s=30, strong=True):
    """費用の合計が最小の、ルートの台数と、降ろす枚数を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        RELAX のどれか。指定すると、その条件を緩める量を最小にし、その中で費用を最小にする。
    limit_s : float
        求解の制限時間（秒）。
    strong : bool
        True なら、足しても答えの変わらない、必要な台数と回数の下限の式を加える。

    Returns
    -------
    Result
        1台ごとの仕事。

    Raises
    ------
    ValueError
        変数か制約の数が、Gurobi 制限版で扱える数を超えたとき。
    """
    routes = list_routes(data)
    pairs = [(i, r) for r, v in enumerate(routes) for i in v.order]
    rows = 2 * len(data.customers) + len(routes) + 2 * len(pairs) + 2 + len(data.customers)
    if max(rows, len(routes) + len(pairs) + 2 * len(data.customers) + 1) > SIZE_LIMIT:
        raise ValueError(f"制約が{rows:,}本になり、制限版で扱える数を超えました")
    cap, low = data.capacity, data.min_drop
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.MIPGap, m.Params.MIPGapAbs = 0, 0.5
        m.Params.TimeLimit, m.Params.Threads, m.Params.Seed = limit_s, 4, 1
        x = m.addVars(len(routes), vtype=GRB.INTEGER)
        y = m.addVars(pairs, vtype=GRB.INTEGER)
        rent = m.addVar(vtype=GRB.INTEGER, ub=GRB.INFINITY if relax == RELAX[0] else 0)
        extra = m.addVars(data.ids, vtype=GRB.INTEGER, ub=GRB.INFINITY if relax == RELAX[1] else 0)
        later = m.addVars(
            data.ids,
            vtype=GRB.INTEGER,
            ub=[c.demand if relax == RELAX[2] else 0 for c in data.customers],
        )
        for i in data.ids:
            c = data.customers[i - 1]
            visits = gp.quicksum(x[r] for r, v in enumerate(routes) if i in v.order)
            m.addConstr(y.sum(i, "*") == c.demand - later[i])
            m.addConstr(visits <= c.max_visits + extra[i])
            if strong and relax != RELAX[2]:
                m.addConstr(visits >= -(-c.demand // cap))
        for r, v in enumerate(routes):
            m.addConstr(y.sum("*", r) <= cap * x[r])
        for i, r in pairs:
            most = min(data.customers[i - 1].demand, cap - low * (len(routes[r].order) - 1))
            m.addConstr(y[i, r] >= low * x[r])
            m.addConstr(y[i, r] <= most * x[r])
        m.addConstr(x.sum() <= data.trucks + rent)
        if strong and relax != RELAX[2]:
            m.addConstr(x.sum() >= -(-sum(c.demand for c in data.customers) // cap))
        amount = {
            None: None,
            RELAX[0]: rent,
            RELAX[1]: extra.sum(),
            RELAX[2]: later.sum(),
        }[relax]
        seconds, need = 0.0, None

        def failed():
            status = "実行不能" if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD) else "未確定"
            return Result(status, candidates=len(routes), seconds=seconds)

        if amount is not None:
            m.setObjective(amount)
            m.optimize()
            seconds += m.Runtime
            if m.Status != GRB.OPTIMAL:
                return failed()
            need = round(m.ObjVal)
            m.addConstr(amount == need)
        m.setObjective(gp.quicksum(v.cost * x[r] for r, v in enumerate(routes)))
        m.optimize()
        seconds += m.Runtime
        if not m.SolCount:
            return failed()
        trucks = []
        for r, v in enumerate(routes):
            if (count := round(x[r].X)) > 0:
                trucks += share(data, v, count, [round(y[i, r].X) for i in v.order])
        left = {i: round(later[i].X) for i in data.ids if later[i].X > 0.5}
        status, gap = "最適" if m.Status == GRB.OPTIMAL else "未確定", m.MIPGap
        loose = m.relax()
        loose.Params.OutputFlag = 0
        loose.optimize()
        cost = sum(t.route.cost for t in trucks)
        return Result(
            status, tuple(trucks), cost, need, left, len(routes), loose.ObjVal, gap, seconds
        )


def visits_of(trucks):
    """届け先の番号から、荷受けの回数への対応。"""
    return Counter(i for t in trucks for i in t.route.order)


def audit(data, trucks, left=None):
    """計画全体を、入力から検算する。

    Returns
    -------
    tuple
        (費用の合計, 違反の並び)。
    """
    problems, cost, got = [], 0, Counter()
    for k, t in enumerate(trucks, 1):
        order = t.route.order
        cost += data.truck_yen + data.minute_yen * distance(data, order)
        cost += data.visit_yen * len(order)
        if sum(t.drops) > data.capacity:
            problems.append(f"{k}台目が{sum(t.drops) - data.capacity}枚積みすぎる")
        if min(t.drops) < data.min_drop or any(n != int(n) for n in t.drops):
            problems.append(f"{k}台目の降ろす枚数が、最低の枚数より少ないか、整数でない")
        if len(order) > data.max_stops or len(set(order)) != len(order):
            problems.append(f"{k}台目の回る届け先が多すぎるか、重複している")
        got.update(dict(zip(order, t.drops, strict=True)))
    visits = visits_of(trucks)
    for i in data.ids:
        c = data.customers[i - 1]
        if got[i] + (left or {}).get(i, 0) != c.demand:
            problems.append(f"{c.name}に届く枚数が、注文と違う")
        if visits[i] > c.max_visits:
            problems.append(f"{c.name}の荷受けが{visits[i]}回で、多すぎる")
    if len(trucks) > data.trucks:
        problems.append(f"トラックが{len(trucks) - data.trucks}台足りない")
    return cost, problems


def by_hand(data, limit_s=30):
    """今のやり方。積載量以上の注文は、まず満載で直行し、残った端数は分けずに積み合わせる。

    端数が1回の最低の枚数より少なければ、直行の1台から足りない分を回す。積み合わせは、
    このやり方の中で費用が最小のものを選ぶ。

    Returns
    -------
    tuple of Truck or None
        計画が立たなければ None。
    """
    direct, rest = [], {}
    for i in data.ids:
        full, part = divmod(data.customers[i - 1].demand, data.capacity)
        short = max(data.min_drop - part, 0) if full and part else 0
        loads = [data.capacity] * full
        if short:
            loads[-1], part = data.capacity - short, part + short
        direct += [Truck(route_of(data, (i,)), (n,)) for n in loads]
        if part:
            rest[i] = part
    if len(direct) > data.trucks:
        return None
    if not rest:
        return tuple(direct)
    keep = [0, *rest]
    small = replace(
        data,
        customers=tuple(
            replace(data.customers[i - 1], demand=n, max_visits=1) for i, n in rest.items()
        ),
        travel=tuple(tuple(data.travel[i][j] for j in keep) for i in keep),
        trucks=data.trucks - len(direct),
    )
    found = solve(small, limit_s=limit_s)
    if found.status != "最適":
        return None
    mixed = [
        Truck(route_of(data, tuple(keep[i] for i in t.route.order)), t.drops) for t in found.trucks
    ]
    return tuple(direct + mixed)


def least_trucks(data):
    """枚数の合計だけから決まる、必要な台数の下限。"""
    return math.ceil(sum(c.demand for c in data.customers) / data.capacity)
