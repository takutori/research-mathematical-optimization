"""どの車庫のトラックが、どの店を、どの順に回るかを決める。入口は solve。"""

import csv
import json
from dataclasses import dataclass
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("トラックを借りる", "納品を別の日に回す")
ROUTE_LIMIT = 2000


@dataclass(frozen=True)
class Depot:
    """車庫。x と y は位置（km）、trucks は使えるトラックの台数。"""

    name: str
    x: float
    y: float
    trucks: int


@dataclass(frozen=True)
class Store:
    """店。

    x と y は位置（km）、demand は納品するかご車の台数、minutes は荷降ろしの時間（分）、
    early と late は荷降ろしを始めてよい時刻の範囲（0時からの分）。
    """

    name: str
    x: float
    y: float
    demand: int
    minutes: int
    early: int
    late: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    travel[i][j] は移動時間（分）。番号は、車庫が0から、店がその続き。
    capacity は積載量（かご車の台数）、work_limit は1台が出てから戻るまでの上限（分）、
    max_stops は1台が回る店の数の上限。truck_yen は1台を出す費用、minute_yen は移動1分の費用。
    """

    depots: tuple
    stores: tuple
    travel: tuple
    capacity: int
    start: int
    end: int
    work_limit: int
    max_stops: int
    truck_yen: int
    minute_yen: int

    def store(self, i):
        """点の番号から店を得る。"""
        return self.stores[i - len(self.depots)]

    def name(self, i):
        """点の番号から名前を得る。"""
        return self.depots[i].name if i < len(self.depots) else self.store(i).name

    @property
    def store_ids(self):
        """店の点の番号。"""
        return range(len(self.depots), len(self.depots) + len(self.stores))


@dataclass(frozen=True)
class Route:
    """1台の回り方。

    depot は車庫、order は回る店の番号の並び、load は積む量、travel は移動時間の合計（分）、
    depart と back は車庫を出る時刻と戻る時刻、cost は費用（円）。
    """

    depot: int
    order: tuple
    load: int
    travel: int
    depart: int
    back: int
    cost: int


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。routes は使うルート、cost は費用の合計（円）、
    amount は緩めた量、dropped は納品しない店、candidates は書き出したルートの数、
    bound は整数の条件を外した費用、seconds は選ぶ計算の時間（秒）。
    """

    status: str
    routes: tuple = ()
    cost: int | None = None
    amount: int | None = None
    dropped: tuple = ()
    candidates: int = 0
    bound: float | None = None
    seconds: float = 0.0


def clock(minute):
    """0時からの分を、9:05 の形にする。"""
    return f"{int(minute) // 60}:{int(minute) % 60:02d}"


def minute_of(text):
    """9:05 の形を、0時からの分にする。"""
    hour, minute = text.split(":")
    return int(hour) * 60 + int(minute)


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        名前の重複、負の数、逆転した時間帯、表の大きさの不一致などがあるとき。
    """
    names = [p.name for p in (*data.depots, *data.stores)]
    size = len(names)
    if not data.depots or not data.stores:
        raise ValueError("車庫か店がありません")
    if len(set(names)) != size:
        raise ValueError("車庫か店の名前が重複しています")
    if len(data.travel) != size or any(len(row) != size for row in data.travel):
        raise ValueError("移動時間の表の大きさが、車庫と店の数に合いません")
    if any(data.travel[i][j] <= 0 for i in range(size) for j in range(size) if i != j):
        raise ValueError("移動時間は正の数にしてください")
    for d in data.depots:
        if d.trucks < 0 or d.trucks != int(d.trucks):
            raise ValueError(f"{d.name}：トラックの台数は0以上の整数にしてください")
    for s in data.stores:
        if s.demand < 1 or s.demand != int(s.demand) or s.minutes < 0 or s.early > s.late:
            raise ValueError(f"{s.name}：需要、荷降ろしの時間、時間帯を確かめてください")
    if data.capacity < 1 or data.work_limit <= 0 or data.max_stops < 1 or data.start >= data.end:
        raise ValueError("積載量、勤務時間、店の数の上限、営業時間を確かめてください")
    if data.truck_yen < 0 or data.minute_yen < 0:
        raise ValueError("費用は0以上にしてください")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        depots.csv、stores.csv、travel.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """

    def table(name):
        with (folder / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    depots = tuple(
        Depot(r["name"], float(r["x_km"]), float(r["y_km"]), int(r["trucks"]))
        for r in table("depots.csv")
    )
    stores = tuple(
        Store(
            r["name"],
            float(r["x_km"]),
            float(r["y_km"]),
            int(r["demand"]),
            int(r["minutes"]),
            minute_of(r["early"]),
            minute_of(r["late"]),
        )
        for r in table("stores.csv")
    )
    rows = {r["from"]: r for r in table("travel.csv")}
    names = [p.name for p in (*depots, *stores)]
    try:
        travel = tuple(tuple(int(rows[a][b]) for b in names) for a in names)
    except KeyError as error:
        raise ValueError(f"移動時間の表に {error} がありません") from error
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    data = Data(
        depots,
        stores,
        travel,
        s["capacity"],
        minute_of(s["start"]),
        minute_of(s["end"]),
        s["work_limit"],
        s["max_stops"],
        s["truck_yen"],
        s["minute_yen"],
    )
    check(data)
    return data


def list_routes(data):
    """1台で回れるルートを、車庫と店の組ごとに1本ずつ、全部書き出す。

    店を1件ずつ後ろにつなぎ、積みすぎか、時間帯に遅れた時点で打ち切る。
    同じ車庫と同じ店の組では、移動が最も短い順番だけを残す。

    Returns
    -------
    list of Route
        書き出したルート。

    Notes
    -----
    now は最も早い荷降ろしの終わり、pure は待たないとした経過時間、latest は時間帯に
    遅れない最も遅い出発の時刻。戻る時刻は max(最も早い戻り, 出発 + pure) になるので、
    最も短い勤務は max(最も早い戻り - latest, pure) である。
    """
    check(data)
    best, c = {}, data.travel

    def extend(depot, order, load, now, pure, latest, travel):
        here = order[-1] if order else depot
        if order:
            back, total = now + c[here][depot], pure + c[here][depot]
            leave = min(latest, back - total)
            if back <= data.end and back - leave <= data.work_limit:
                key, length = (depot, frozenset(order)), travel + c[here][depot]
                old = best.get(key)
                if old is None or (length, back - leave) < (old.travel, old.back - old.depart):
                    cost = data.truck_yen + data.minute_yen * length
                    best[key] = Route(depot, order, load, length, leave, back, cost)
        if len(order) == data.max_stops:
            return
        for j in data.store_ids:
            s = data.store(j)
            begin = max(now + c[here][j], s.early)
            if j in order or load + s.demand > data.capacity or begin > s.late:
                continue
            reach = pure + c[here][j]
            extend(
                depot,
                (*order, j),
                load + s.demand,
                begin + s.minutes,
                reach + s.minutes,
                min(latest, s.late - reach),
                travel + c[here][j],
            )

    for depot in range(len(data.depots)):
        extend(depot, (), 0, data.start, 0, data.end, 0)
    return list(best.values())


def solve(data, relax=None, limit_s=30, routes=None):
    """ルートを書き出し、費用の合計が最小の組を選ぶ。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        RELAX のどれか。指定すると、その条件を緩める量を最小にし、その中で費用を最小にする。
    limit_s : float
        選ぶ計算の制限時間（秒）。
    routes : list of Route, optional
        書き出し済みのルート。なければ list_routes で作る。

    Returns
    -------
    Result
        使うルート。

    Raises
    ------
    ValueError
        ルートの数が、Gurobi 制限版で扱える数を超えたとき。
    """
    routes = list_routes(data) if routes is None else routes
    extra = len(data.stores) if relax == "納品を別の日に回す" else 0
    if len(routes) + extra + len(data.depots) > ROUTE_LIMIT:
        raise ValueError(f"ルートが{len(routes):,}本あり、制限版で扱える数を超えました")
    if not routes:
        return Result("実行不能")
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.MIPGap, m.Params.MIPGapAbs = 0, 0.5
        m.Params.TimeLimit, m.Params.Threads, m.Params.Seed = limit_s, 4, 1
        x = m.addVars(len(routes), vtype=GRB.BINARY)
        skip = m.addVars(data.store_ids, vtype=GRB.BINARY, ub=1 if extra else 0)
        rent = m.addVars(len(data.depots), vtype=GRB.INTEGER)
        for i in data.store_ids:
            m.addConstr(
                gp.quicksum(x[r] for r, v in enumerate(routes) if i in v.order) == 1 - skip[i]
            )
        for d, depot in enumerate(data.depots):
            used = gp.quicksum(x[r] for r, v in enumerate(routes) if v.depot == d)
            m.addConstr(used <= depot.trucks + rent[d])
        if relax != "トラックを借りる":
            m.addConstr(rent.sum() == 0)
        cost = gp.quicksum(v.cost * x[r] for r, v in enumerate(routes))
        amount = {None: None, RELAX[0]: rent.sum(), RELAX[1]: skip.sum()}[relax]
        seconds, need = 0.0, None
        if amount is not None:
            m.setObjective(amount)
            m.optimize()
            seconds += m.Runtime
            if m.Status != GRB.OPTIMAL:
                status = "実行不能" if m.Status == GRB.INFEASIBLE else "未確定"
                return Result(status, candidates=len(routes), seconds=seconds)
            need = round(m.ObjVal)
            m.addConstr(amount == need)
        m.setObjective(cost)
        m.optimize()
        seconds += m.Runtime
        if m.Status == GRB.INFEASIBLE:
            return Result("実行不能", candidates=len(routes), seconds=seconds)
        if not m.SolCount:
            return Result("未確定", candidates=len(routes), seconds=seconds)
        status = "最適" if m.Status == GRB.OPTIMAL else "未確定"
        chosen = sorted(
            (v for r, v in enumerate(routes) if x[r].X > 0.5), key=lambda v: (v.depot, v.depart)
        )
        dropped = tuple(i for i in data.store_ids if skip[i].X > 0.5)
        loose = m.relax()
        loose.Params.OutputFlag = 0
        loose.optimize()
        return Result(
            status,
            tuple(chosen),
            sum(v.cost for v in chosen),
            need,
            dropped,
            len(routes),
            loose.ObjVal,
            seconds,
        )


def timeline(data, depot, order, depart):
    """決めた時刻に車庫を出て、できるだけ早く回ったときの時刻を計算し、違反を調べる。

    求解とルートの書き出しは使わない。

    Returns
    -------
    tuple
        (行の並び, 戻る時刻, 違反の並び)。行は (種類, 点, 始まり, 終わり) で、
        種類は 移動・待ち・荷降ろし。
    """
    rows, problems, now, here, load = [], [], depart, depot, 0
    if depart < data.start:
        problems.append("営業の前に車庫を出る")
    for i in order:
        s, arrive = data.store(i), now + data.travel[here][i]
        rows.append(("移動", i, now, arrive))
        begin = max(arrive, s.early)
        if begin > arrive:
            rows.append(("待ち", i, arrive, begin))
        if begin > s.late:
            problems.append(f"{s.name}に{begin - s.late}分遅れる")
        now, here, load = begin + s.minutes, i, load + s.demand
        rows.append(("荷降ろし", i, begin, now))
    back = now + data.travel[here][depot]
    rows.append(("移動", depot, now, back))
    if back > data.end:
        problems.append(f"車庫に戻るのが{back - data.end}分遅れる")
    if back - depart > data.work_limit:
        problems.append(f"勤務が{back - depart - data.work_limit}分長い")
    if load > data.capacity:
        problems.append(f"かご車{load - data.capacity}台分を積みすぎる")
    if len(order) > data.max_stops:
        problems.append("回る店が多すぎる")
    return rows, back, problems


def audit(data, routes, dropped=()):
    """計画全体を、入力から検算する。

    Returns
    -------
    tuple
        (費用の合計, 違反の並び)。
    """
    problems, cost = [], 0
    for v in routes:
        problems += timeline(data, v.depot, v.order, v.depart)[2]
        cost += data.truck_yen + data.minute_yen * distance(data, v.depot, v.order)
    served = sorted(i for v in routes for i in v.order)
    if served != sorted(set(data.store_ids) - set(dropped)):
        problems.append("納品しない店か、2回納品する店がある")
    for d, depot in enumerate(data.depots):
        used = sum(v.depot == d for v in routes)
        if used > depot.trucks:
            problems.append(f"{depot.name}のトラックが{used - depot.trucks}台足りない")
    return cost, problems


def leave_time(data, depot, order):
    """違反がなく、最も遅く車庫を出られる時刻を1分ずつ探す。なければ None。

    出発を遅らせて直せる違反は、勤務時間だけである。
    """
    rows, back, problems = timeline(data, depot, order, data.start)
    if [p for p in problems if "勤務" not in p]:
        return None
    pure = 0
    for kind, _, begin, finish in rows:
        pure += 0 if kind == "待ち" else finish - begin
    for depart in range(back - pure, data.start - 1, -1):
        if not timeline(data, depot, order, depart)[2]:
            return depart
    return None


def distance(data, depot, order):
    """車庫を出て、順に回り、同じ車庫に戻るまでの移動時間（分）。"""
    total, here = 0, depot
    for i in (*order, depot):
        total, here = total + data.travel[here][i], i
    return total


def by_hand(data):
    """今のやり方。締め切りの早い店から順に、近い車庫のトラックの、移動が最も増えない所へ入れる。

    入らなければ、その車庫の新しいトラックを使う。それもなければ、次に近い車庫を試す。

    Returns
    -------
    tuple of Route or None
        入らない店が出たら None。
    """
    lots = {d: [] for d in range(len(data.depots))}
    for i in sorted(data.store_ids, key=lambda i: (data.store(i).late, i)):
        for depot in sorted(lots, key=lambda d: data.travel[d][i]):
            options = []
            for k, order in enumerate(lots[depot]):
                for place in range(len(order) + 1):
                    new = [*order[:place], i, *order[place:]]
                    if leave_time(data, depot, new) is not None:
                        grow = distance(data, depot, new) - distance(data, depot, order)
                        options.append((grow, k, new))
            if options:
                _, k, new = min(options)
                lots[depot][k] = new
                break
            free = len(lots[depot]) < data.depots[depot].trucks
            if free and leave_time(data, depot, [i]) is not None:
                lots[depot].append([i])
                break
        else:
            return None
    routes = []
    for depot, orders in lots.items():
        for order in orders:
            leave = leave_time(data, depot, order)
            travel = distance(data, depot, order)
            back = timeline(data, depot, order, leave)[1]
            load = sum(data.store(i).demand for i in order)
            cost = data.truck_yen + data.minute_yen * travel
            routes.append(Route(depot, tuple(order), load, travel, leave, back, cost))
    return tuple(sorted(routes, key=lambda v: (v.depot, v.depart)))
