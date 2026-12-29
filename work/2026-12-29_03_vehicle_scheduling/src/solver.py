"""時刻の決まった便を、最小の台数で、その中で空車の移動が最も短くなるように割り当てる。"""

import csv
import json
from dataclasses import dataclass
from pathlib import Path

import gurobipy as gp
import networkx as nx
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("バスを借りる", "便を断る", "準備の時間を縮める")
KINDS = ("大型", "中型")
SIZE_LIMIT = 2000


@dataclass(frozen=True)
class Trip:
    """時刻の決まった便。

    origin と dest は出発地と到着地の番号、start と end は時刻（0時からの分）、large は大型バスで
    なければ乗り切れない便かどうか。
    """

    name: str
    origin: int
    dest: int
    start: int
    end: int
    large: bool


@dataclass(frozen=True)
class Data:
    """入力データ。

    places は (名前, x, y) の並びで、0番が車庫。travel[i][j] は空車での移動時間（分）。
    fleet は大型と中型の台数、ready は便が終わってから次へ動き出すまでの準備の時間（分）。
    """

    places: tuple
    trips: tuple
    travel: tuple
    fleet: tuple
    ready: int

    @property
    def ids(self):
        """便の番号。"""
        return range(len(self.trips))


@dataclass(frozen=True)
class Bus:
    """1台の仕事。kind は 0 が大型、1 が中型。trips は便の番号の並び。"""

    kind: int
    trips: tuple


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。buses は1台ごとの仕事、empty は空車の移動の合計（分）、
    amount は緩めた量、refused は断る便の番号、bus_bound と empty_bound は整数の条件を外した
    ときの、台数と空車の移動、variables は変数の数、seconds は計算の時間（秒）。
    """

    status: str
    buses: tuple = ()
    empty: int | None = None
    amount: int | None = None
    refused: tuple = ()
    bus_bound: float | None = None
    empty_bound: float | None = None
    variables: int = 0
    seconds: float = 0.0


def minute_of(text):
    """「8:30」を、0時からの分に直す。"""
    hour, minute = text.split(":")
    return 60 * int(hour) + int(minute)


def clock(minute):
    """0時からの分を「8:30」の形にする。"""
    return f"{int(minute) // 60}:{int(minute) % 60:02d}"


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        名前の重複、終わりが始まりより前の便、表の大きさの不一致などがあるとき。
    """
    size, names = len(data.places), [p[0] for p in data.places]
    if not data.trips:
        raise ValueError("便がありません")
    if len(set(names)) != size or len({t.name for t in data.trips}) != len(data.trips):
        raise ValueError("場所か便の名前が重複しています")
    if len(data.travel) != size or any(len(row) != size for row in data.travel):
        raise ValueError("移動時間の表の大きさが、場所の数と合いません")
    for i in range(size):
        if data.travel[i][i] != 0 or any(data.travel[i][j] <= 0 for j in range(size) if j != i):
            raise ValueError("移動時間は、同じ場所なら0、違う場所なら正の数にしてください")
    for t in data.trips:
        if not (1 <= t.origin < size and 1 <= t.dest < size):
            raise ValueError(f"{t.name}：出発地と到着地を確かめてください")
        if t.end <= t.start:
            raise ValueError(f"{t.name}：終わりを、始まりより後にしてください")
    if len(data.fleet) != len(KINDS) or min(data.fleet) < 0 or data.ready < 0:
        raise ValueError("台数と準備の時間は、0以上にしてください")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        places.csv、trips.csv、travel.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """

    def table(name):
        with (folder / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    places = tuple((r["name"], float(r["x_km"]), float(r["y_km"])) for r in table("places.csv"))
    names = [p[0] for p in places]
    rows = {r["from"]: r for r in table("travel.csv")}
    try:
        travel = tuple(tuple(int(rows[a][b]) for b in names) for a in names)
        trips = tuple(
            Trip(
                r["name"],
                names.index(r["origin"]),
                names.index(r["dest"]),
                minute_of(r["start"]),
                minute_of(r["end"]),
                {"大型": True, "どちらでも": False}[r["size"]],
            )
            for r in table("trips.csv")
        )
    except (KeyError, ValueError) as error:
        raise ValueError(f"場所の名前か値が正しくありません：{error}") from error
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    data = Data(places, trips, travel, (s["large_buses"], s["medium_buses"]), s["ready_minutes"])
    check(data)
    return data


def follows(data, i, j):
    """便 i を終えたバスが、準備と空車の移動をして、便 j に間に合うか。"""
    a, b = data.trips[i], data.trips[j]
    return a.end + data.ready + data.travel[a.dest][b.origin] <= b.start


def is_order(data):
    """続けてできる関係が推移的になるための、十分条件を満たすか。

    移動時間が三角不等式を満たし、どの便も、出発地から到着地への空車の移動より短くないこと。
    """
    c, size = data.travel, range(len(data.places))
    direct = all(c[i][k] <= c[i][j] + c[j][k] for i in size for j in size for k in size)
    return direct and all(t.end - t.start >= c[t.origin][t.dest] for t in data.trips)


def solve(data, relax=None, extra=0, limit_s=30):
    """台数を最小にし、その台数の中で、空車の移動の合計を最小にする。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        RELAX の初めの2つのどれか。指定すると、先にその条件を緩める量を最小にする。
    extra : int
        最小の台数より、何台まで多く使ってよいか。
    limit_s : float
        計算1回の制限時間（秒）。

    Returns
    -------
    Result
        1台ごとの仕事。

    Raises
    ------
    ValueError
        変数の数が、Gurobi 制限版で扱える数を超えたとき。
    """
    check(data)
    trips, c = data.trips, data.travel
    can = [(h, i) for h in (0, 1) for i in data.ids if h == 0 or not trips[i].large]
    links = [(h, i, j) for h, i in can for k, j in can if h == k and follows(data, i, j)]
    count = 2 * len(can) + len(links) + len(trips) + 2
    if count > SIZE_LIMIT:
        raise ValueError(f"変数が{count:,}個になり、制限版で扱える数を超えました")
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.MIPGap, m.Params.MIPGapAbs = 0, 0.5
        m.Params.TimeLimit, m.Params.Threads, m.Params.Seed = limit_s, 4, 1
        out = m.addVars(can, vtype=GRB.BINARY)
        back = m.addVars(can, vtype=GRB.BINARY)
        x = m.addVars(links, vtype=GRB.BINARY)
        refuse = m.addVars(data.ids, vtype=GRB.BINARY, ub=1 if relax == RELAX[1] else 0)
        rent = m.addVars(2, vtype=GRB.INTEGER, ub=GRB.INFINITY if relax == RELAX[0] else 0)
        for h, i in can:
            m.addConstr(out[h, i] + x.sum(h, "*", i) == back[h, i] + x.sum(h, i, "*"))
        for i in data.ids:
            done = gp.quicksum(out[h, k] + x.sum(h, "*", k) for h, k in can if k == i)
            m.addConstr(done == 1 - refuse[i])
        for h in (0, 1):
            m.addConstr(out.sum(h, "*") <= data.fleet[h] + rent[h])
        empty = gp.quicksum(
            c[0][trips[i].origin] * out[h, i] + c[trips[i].dest][0] * back[h, i] for h, i in can
        ) + gp.quicksum(c[trips[i].dest][trips[j].origin] * x[h, i, j] for h, i, j in links)
        seconds, bounds, need = 0.0, [], None

        def failed():
            status = "実行不能" if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD) else "未確定"
            return Result(status, variables=count, seconds=seconds)

        goals = {None: [], RELAX[0]: [rent.sum()], RELAX[1]: [refuse.sum()]}[relax]
        for step, goal in enumerate([*goals, out.sum(), empty]):
            m.setObjective(goal)
            m.update()
            loose = m.relax()
            loose.Params.OutputFlag = 0
            loose.optimize()
            m.optimize()
            seconds += m.Runtime
            if m.Status != GRB.OPTIMAL:
                return failed()
            bounds.append(loose.ObjVal)
            value = round(m.ObjVal)
            if step < len(goals):
                need = value
                m.addConstr(goal == need)
            elif step == len(goals):
                m.addConstr(goal <= value + extra)
        after = {(h, i): j for h, i, j in links if x[h, i, j].X > 0.5}
        buses = []
        for h, i in can:
            if out[h, i].X > 0.5:
                order = [i]
                while (h, order[-1]) in after:
                    order.append(after[h, order[-1]])
                buses.append(Bus(h, tuple(order)))
        buses.sort(key=lambda b: (b.kind, trips[b.trips[0]].start, b.trips))
        refused = tuple(i for i in data.ids if refuse[i].X > 0.5)
        return Result(
            "最適", tuple(buses), value, need, refused, bounds[-2], bounds[-1], count, seconds
        )


def apart(data, ids=None):
    """どの2つも同じバスではできない便を、できるだけ多く選ぶ。

    「続けてできる」を何回かたどって行ける組も、同じバスでできる組とみなす。その関係は順序に
    なるので、最大マッチングと最小点被覆（König の定理）から、最大の反鎖が得られる。

    Parameters
    ----------
    data : Data
        入力。
    ids : iterable of int, optional
        調べる便の番号。なければ全部の便。

    Returns
    -------
    tuple of int
        選んだ便の番号。台数は、この数より少なくできない。
    """
    ids = sorted(data.ids if ids is None else ids)
    graph = nx.DiGraph()
    # たどる途中では、ids 以外の便も使える。
    graph.add_nodes_from(data.ids)
    graph.add_edges_from((i, j) for i in data.ids for j in data.ids if follows(data, i, j))
    reach = {i: nx.descendants(graph, i) for i in ids}
    pairs = nx.Graph()
    left = [("前", i) for i in ids]
    pairs.add_nodes_from(left)
    pairs.add_nodes_from(("後", i) for i in ids)
    pairs.add_edges_from((("前", i), ("後", j)) for i in ids for j in ids if j in reach[i])
    matching = nx.bipartite.hopcroft_karp_matching(pairs, left)
    cover = nx.bipartite.to_vertex_cover(pairs, matching, left)
    return tuple(i for i in ids if ("前", i) not in cover and ("後", i) not in cover)


def most_at_once(data):
    """同じ時刻に走っている便の、最大の数。"""
    return max(sum(t.start <= s.start < t.end for t in data.trips) for s in data.trips)


def timeline(data, bus):
    """1台の1日を、時刻の順に並べ、違反を調べる。求解のモデルは使わない。

    Returns
    -------
    tuple
        (行の並び, 違反の並び)。行は (種類, 便の番号か None, 始まり, 終わり) で、種類は
        回送・準備・待機・便。
    """
    c, trips = data.travel, [data.trips[i] for i in bus.trips]
    first = trips[0]
    rows = [("回送", None, first.start - c[0][first.origin], first.start)]
    problems = []
    for k, (i, t) in enumerate(zip(bus.trips, trips, strict=True)):
        if t.large and bus.kind == 1:
            problems.append(f"{t.name}を中型バスで走る")
        rows.append(("便", i, t.start, t.end))
        if k + 1 == len(trips):
            break
        begin = t.end + data.ready
        reach = begin + c[t.dest][trips[k + 1].origin]
        rows += [("準備", None, t.end, begin), ("回送", None, begin, reach)]
        if reach > trips[k + 1].start:
            problems.append(f"{trips[k + 1].name}に{reach - trips[k + 1].start}分遅れる")
        rows.append(("待機", None, reach, trips[k + 1].start))
    rows.append(("回送", None, trips[-1].end, trips[-1].end + c[trips[-1].dest][0]))
    return rows, problems


def audit(data, buses, refused=()):
    """計画全体を、入力から検算する。

    Returns
    -------
    tuple
        (空車の移動の合計, 違反の並び)。
    """
    problems, empty = [], 0
    for bus in buses:
        rows, wrong = timeline(data, bus)
        problems += wrong
        empty += sum(end - begin for kind, _, begin, end in rows if kind == "回送")
    if sorted(i for b in buses for i in b.trips) != sorted(set(data.ids) - set(refused)):
        problems.append("走らない便か、2台が走る便がある")
    for h, name in enumerate(KINDS):
        if (over := sum(b.kind == h for b in buses) - data.fleet[h]) > 0:
            problems.append(f"{name}バスが{over}台足りない")
    return empty, problems


def by_hand(data):
    """今のやり方。早い便から順に、間に合うバスのうち最も近いバスに割り当てる。

    間に合うバスがなければ、車庫から新しく出す。大型でなくてよい便には、中型から出す。

    Returns
    -------
    tuple of Bus or None
        バスが足りなくなれば None。
    """
    buses, left = [], list(data.fleet)
    for i in sorted(data.ids, key=lambda i: (data.trips[i].start, i)):
        t = data.trips[i]
        ready = [
            (data.travel[data.trips[b.trips[-1]].dest][t.origin], -b.kind, k)
            for k, b in enumerate(buses)
            if follows(data, b.trips[-1], i) and not (t.large and b.kind == 1)
        ]
        if ready:
            k = min(ready)[2]
            buses[k] = Bus(buses[k].kind, (*buses[k].trips, i))
            continue
        kind = next((h for h in ((0,) if t.large else (1, 0)) if left[h]), None)
        if kind is None:
            return None
        left[kind] -= 1
        buses.append(Bus(kind, (i,)))
    return tuple(sorted(buses, key=lambda b: (b.kind, data.trips[b.trips[0]].start, b.trips)))
