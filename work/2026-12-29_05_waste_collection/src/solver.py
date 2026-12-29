"""ごみのある道を車に割り当て、空で走る距離が最も短い順路を求める。入口は solve。"""

import csv
import json
import math
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import gurobipy as gp
import networkx as nx
import numpy as np
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
ALL_SUBSETS = 20  # 場所がこの数以下なら、工場を含まない場所の集まりをすべて調べる


@dataclass(frozen=True)
class Road:
    """2か所を結ぶ道。

    a と b は両端の場所の番号、meters は長さ（m）、kg はごみの量（kg）。
    kg が0の道は、通り抜けに使えるが、集める仕事はない。どちらの向きにも走れる。
    """

    a: int
    b: int
    meters: int
    kg: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    places は (名前, x, y) の並びで、x と y は地図の位置（km）。depot は工場の番号、
    trucks は車の台数、capacity は1台に積める量（kg）。drive_kmh は空で走る速さ、
    collect_kmh は集めながら走る速さ（km/時）で、時間の表示にだけ使う。
    """

    places: tuple
    roads: tuple
    depot: int
    trucks: int
    capacity: int
    drive_kmh: float
    collect_kmh: float

    @property
    def jobs(self):
        """ごみのある道の番号の並び。"""
        return [e for e, r in enumerate(self.roads) if r.kg > 0]

    def name(self, e):
        """道の番号から「両端の名前」を得る。"""
        return f"{self.places[self.roads[e].a][0]}-{self.places[self.roads[e].b][0]}"


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。plans は車ごとの (集める道の番号の並び,
    道の番号から空で走る回数への対応)。empty_m は空で走る距離の合計（m）、
    bound はその下界、aggregate は車を区別しない下界（m）、seconds は求解の時間（秒）。
    """

    status: str
    plans: tuple = ()
    empty_m: int | None = None
    bound: float | None = None
    aggregate: float | None = None
    seconds: float = 0.0


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        名前の重複、存在しない場所、正でない長さや積載量、つながっていない道などがあるとき。
    """
    count = len(data.places)
    if len({p[0] for p in data.places}) != count:
        raise ValueError("場所の名前が重複しています")
    if not 0 <= data.depot < count:
        raise ValueError("工場の場所がありません")
    for r in data.roads:
        if not (0 <= r.a < count and 0 <= r.b < count) or r.a == r.b:
            raise ValueError("道の両端は、違う二つの場所にしてください")
        if r.meters <= 0 or r.kg < 0:
            raise ValueError("道の長さは正、ごみの量は0以上にしてください")
    if data.trucks < 1 or data.capacity <= 0:
        raise ValueError("車の台数と積載量は正の数にしてください")
    if min(data.drive_kmh, data.collect_kmh) <= 0:
        raise ValueError("速さは正の数にしてください")
    reach = nx.node_connected_component(network(data), data.depot)
    lost = [data.name(e) for e in data.jobs if data.roads[e].a not in reach]
    if lost:
        raise ValueError(f"工場から行けない道があります：{'、'.join(lost)}")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        places.csv、roads.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """
    with (folder / "places.csv").open(encoding="utf-8-sig", newline="") as f:
        places = tuple((r["name"], float(r["x_km"]), float(r["y_km"])) for r in csv.DictReader(f))
    number = {p[0]: i for i, p in enumerate(places)}
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        with (folder / "roads.csv").open(encoding="utf-8-sig", newline="") as f:
            roads = tuple(
                Road(number[r["from"]], number[r["to"]], int(r["meters"]), int(r["waste_kg"]))
                for r in csv.DictReader(f)
            )
        depot = number[s["depot"]]
    except KeyError as error:
        raise ValueError(f"場所の表に {error} がありません") from error
    data = Data(
        places, roads, depot, s["trucks"], s["capacity_kg"], s["drive_kmh"], s["collect_kmh"]
    )
    check(data)
    return data


def network(data):
    """道路網のグラフを作る。同じ2か所を結ぶ道が2本あってもよい。"""
    graph = nx.MultiGraph()
    graph.add_nodes_from(range(len(data.places)))
    for e, r in enumerate(data.roads):
        graph.add_edge(r.a, r.b, key=e, meters=r.meters)
    return graph


def islands(data, edges):
    """道の番号の集まりを、つながったかたまりに分け、工場を含まない場所の集合を返す。"""
    graph = nx.Graph((data.roads[e].a, data.roads[e].b) for e in edges)
    graph.add_node(data.depot)
    return [group for group in nx.connected_components(graph) if data.depot not in group]


def quiet(env, limit_s):
    """表示を止め、差が0になるまで解く設定のモデルを作る。"""
    m = gp.Model(env=env)
    m.Params.TimeLimit, m.Params.MIPGap, m.Params.MIPGapAbs = limit_s, 0, 0.5
    m.Params.Threads, m.Params.Seed = 4, 1
    return m


def pack(data, trucks=None, goal="fit", limit_s=10):
    """道を車に詰め込めるかを、走る距離を考えずに調べる（箱詰め問題）。

    Parameters
    ----------
    data : Data
        入力。
    trucks : int, optional
        車の台数。省けば data.trucks。
    goal : str
        "fit" は詰め込めるか、"capacity" は1台の量の最大値の最小化、
        "leave" は集めない量の最小化。
    limit_s : float
        制限時間（秒）。

    Returns
    -------
    tuple
        (状態, 量, 車ごとの道の番号の並び)。量は、"fit" では0。
    """
    trucks, jobs = trucks or data.trucks, data.jobs
    with gp.Env(params={"OutputFlag": 0}) as env, quiet(env, limit_s) as m:
        y = m.addVars(jobs, range(trucks), vtype=GRB.BINARY)
        top = m.addVar(vtype=GRB.INTEGER)
        load = [gp.quicksum(data.roads[e].kg * y[e, k] for e in jobs) for k in range(trucks)]
        for e in jobs:
            m.addConstr(y.sum(e, "*") <= 1 if goal == "leave" else y.sum(e, "*") == 1)
        for k in range(trucks):
            m.addConstr(load[k] <= (top if goal == "capacity" else data.capacity))
        for k in range(1, trucks):
            m.addConstr(load[k] <= load[k - 1])
        total = sum(data.roads[e].kg for e in jobs)
        m.setObjective({"fit": 0, "capacity": top, "leave": total - gp.quicksum(load)}[goal])
        m.optimize()
        if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return "実行不能", None, ()
        if m.Status != GRB.OPTIMAL:
            return "未確定", None, ()
        loads = tuple(tuple(e for e in jobs if y[e, k].X > 0.5) for k in range(trucks))
        return "最適", round(m.ObjVal), loads


def subsets(data):
    """工場を含まない場所の集まり S ごとに、出入り口の道と、空で通る回数の下限を求める。

    下限は、S に触れるごみの量から決まる台数の2倍から、出入り口にあるごみの道の数を
    引いたもの。出入り口のごみの道が奇数本なら、少なくとも1。

    Returns
    -------
    tuple of numpy.ndarray
        (行が集まり、列が道の0-1の行列, 下限の並び)。
    """
    n = len(data.places)
    others = [i for i in range(n) if i != data.depot]
    if n <= ALL_SUBSETS:
        codes = np.arange(1, 1 << len(others), dtype=np.int64)
        member = np.zeros((len(codes), n), dtype=np.int8)
        for bit, i in enumerate(others):
            member[:, i] = codes >> bit & 1
    else:
        member = np.zeros((len(others) + 1, n), dtype=np.int8)
        for row, i in enumerate(others):
            member[row, i] = member[-1, i] = 1
    head = member[:, [r.a for r in data.roads]]
    tail = member[:, [r.b for r in data.roads]]
    cross = (head != tail).astype(np.int8)
    kg = np.array([r.kg for r in data.roads])
    touched = ((head | tail) * kg).sum(axis=1)
    doors = (cross * (kg > 0)).sum(axis=1)
    need = 2 * -(-touched // data.capacity) - doors
    need = np.maximum(need, doors % 2)
    return cross[need > 0], need[need > 0]


def aggregate(data, limit_s=10):
    """車を区別せず、道ごとの空走行の合計だけを決める問題を解く。下界と、効いた式を返す。

    Returns
    -------
    tuple
        (下界 m, 使った式の並び)。式は (道の番号の並び, 下限)。
    """
    cross, need = subsets(data)
    costs = [r.meters for r in data.roads]
    rows, bound = [], 0.0
    with gp.Env(params={"OutputFlag": 0}) as env, quiet(env, limit_s) as m:
        z = m.addVars(len(costs))
        m.setObjective(gp.quicksum(c * z[e] for e, c in enumerate(costs)))
        while True:
            m.optimize()
            if m.Status != GRB.OPTIMAL:
                break
            bound = m.ObjVal
            values = np.array([z[e].X for e in range(len(costs))])
            short = need - cross @ values
            worst = np.argsort(-short, kind="stable")[:30]
            added = [r for r in worst if short[r] > 1e-6]
            if not added:
                break
            for r in added:
                edges = [int(e) for e in np.flatnonzero(cross[r])]
                rows.append((edges, int(need[r])))
                m.addConstr(gp.quicksum(z[e] for e in edges) >= int(need[r]))
        # 残った式で、回数を整数にし、どの場所でも出入りの合計を偶数にして解き直す。
        degree = Counter(i for e in data.jobs for i in (data.roads[e].a, data.roads[e].b))
        for e in range(len(costs)):
            z[e].VType = GRB.INTEGER
        w = m.addVars(len(data.places), vtype=GRB.INTEGER)
        for i in range(len(data.places)):
            near = [e for e, r in enumerate(data.roads) if i in (r.a, r.b)]
            m.addConstr(degree[i] + gp.quicksum(z[e] for e in near) == 2 * w[i])
        m.optimize()
        if m.Status == GRB.OPTIMAL:
            bound = max(bound, m.ObjBound)
    return bound, rows


def solve(data, limit_s=60, strong=True, start=True):
    """ごみのある道をすべて集め、空で走る距離の合計が最も短い割り当てと順路を求める。

    Parameters
    ----------
    data : Data
        入力。
    limit_s : float
        求解の制限時間（秒）。
    strong : bool
        True なら、車を区別しない下界の式と、車の番号の付け替えを除く式を加える。答えは同じ。
    start : bool
        True なら、今のやり方の計画が条件を満たすとき、最初の解にする。

    Returns
    -------
    Result
        車ごとの、集める道と、空で走る回数。
    """
    check(data)
    state = pack(data)[0]
    if state != "最適":
        return Result(state)
    roads, jobs, trucks = data.roads, data.jobs, range(data.trucks)
    every, places = range(len(roads)), range(len(data.places))
    at = [[e for e in every if i in (roads[e].a, roads[e].b)] for i in places]
    lower, rows = aggregate(data) if strong else (0.0, [])
    with gp.Env(params={"OutputFlag": 0}) as env, quiet(env, limit_s) as m:
        m.Params.LazyConstraints = 1
        x = m.addVars(every, trucks, vtype=GRB.INTEGER)
        y = m.addVars(jobs, trucks, vtype=GRB.BINARY)
        w = m.addVars(places, trucks, vtype=GRB.INTEGER)

        def passes(edges, k):
            """車 k が edges を通る回数の合計。"""
            return gp.quicksum(x[e, k] for e in edges) + gp.quicksum(
                y[e, k] for e in edges if (e, k) in y
            )

        m.addConstrs(y.sum(e, "*") == 1 for e in jobs)
        m.addConstrs(
            gp.quicksum(roads[e].kg * y[e, k] for e in jobs) <= data.capacity for k in trucks
        )
        m.addConstrs(passes(at[i], k) == 2 * w[i, k] for i in places for k in trucks)
        empty = gp.quicksum(roads[e].meters * x[e, k] for e in every for k in trucks)
        m.setObjective(empty, GRB.MINIMIZE)
        if strong:
            m.addConstr(empty >= lower - 1e-6)
            for edges, need in rows:
                m.addConstr(gp.quicksum(x[e, k] for e in edges for k in trucks) >= need)
            # 工場から遠い道の順に、初めて使う車の番号を小さいほうから付ける。
            far = nx.single_source_dijkstra_path_length(network(data), data.depot, weight="meters")
            order = sorted(jobs, key=lambda e: (-far[roads[e].a] - far[roads[e].b], e))
            for place, e in enumerate(order):
                for k in trucks:
                    if k > place:
                        m.addConstr(y[e, k] == 0)
                    elif k:
                        m.addConstr(y[e, k] <= gp.quicksum(y[f, k - 1] for f in order[:place]))
        if start:
            plan = by_hand(data)
            if len(plan) <= data.trucks:
                begin(data, x, y, plan, order if strong else jobs)

        def callback(model, where):
            if where != GRB.Callback.MIPSOL:
                return
            xs, ys = model.cbGetSolution(x), model.cbGetSolution(y)
            for k in trucks:
                done = [e for e in jobs if ys[e, k] > 0.5]
                used = done + [e for e in every if xs[e, k] > 0.5]
                for group in islands(data, used):
                    inside = [e for e in done if roads[e].a in group]
                    door = [e for e in every if (roads[e].a in group) != (roads[e].b in group)]
                    if inside:
                        # 同じ式は、どの車にも当てはまるので、全部の車に足す。
                        for truck in trucks:
                            for e in inside:
                                model.cbLazy(passes(door, truck) >= 2 * y[e, truck])

        m.optimize(callback)
        seconds = m.Runtime
        if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", seconds=seconds)
        if not m.SolCount:
            return Result("未確定", aggregate=lower, seconds=seconds)
        plans = []
        for k in trucks:
            done = tuple(e for e in jobs if y[e, k].X > 0.5)
            times = {e: round(x[e, k].X) for e in every if x[e, k].X > 0.5}
            for group in islands(data, [*done, *times]):
                times = {e: v for e, v in times.items() if roads[e].a not in group}
            plans.append((done, times))
        return Result(
            "最適" if m.Status == GRB.OPTIMAL else "未確定",
            tuple(plans),
            sum(roads[e].meters * v for _, times in plans for e, v in times.items()),
            m.ObjBound,
            lower,
            seconds,
        )


def begin(data, x, y, plan, order):
    """順路の並び plan を、求解の最初の解として渡す。車の番号は、order で初めて出る順に付ける。"""
    served = [[e for _, _, e, collect in legs if collect] for legs in plan]
    first = sorted(range(len(plan)), key=lambda t: min(order.index(e) for e in served[t]))
    for k in range(data.trucks):
        legs = plan[first[k]] if k < len(plan) else []
        spare = Counter(e for _, _, e, collect in legs if not collect)
        for e in range(len(data.roads)):
            x[e, k].Start = spare[e]
        for e in data.jobs:
            y[e, k].Start = int((e, True) in {(leg[2], leg[3]) for leg in legs})


def route(data, done, extra):
    """集める道と、空で走る回数から、工場を出て戻る順路を1本作る（Euler閉路）。

    Parameters
    ----------
    data : Data
        入力。
    done : sequence of int
        集める道の番号。
    extra : dict of int to int
        道の番号から、空で走る回数への対応。

    Returns
    -------
    list of tuple
        (出る場所, 着く場所, 道の番号, 集めるか)。最初に通るときに集める。
    """
    graph = nx.MultiGraph()
    graph.add_node(data.depot)
    for e, k in (Counter(done) + Counter(extra)).items():
        for copy in range(k):
            graph.add_edge(data.roads[e].a, data.roads[e].b, key=(e, copy))
    if not graph.number_of_edges():
        return []
    legs, left = [], set(done)
    for a, b, (e, _) in nx.eulerian_circuit(graph, source=data.depot, keys=True):
        legs.append((a, b, e, e in left))
        left.discard(e)
    return legs


def audit(data, plan):
    """車ごとの順路をたどり、量と距離を計算して、要望に反する点を並べる。求解のモデルは使わない。

    Parameters
    ----------
    data : Data
        入力。
    plan : sequence of list
        車ごとの、route と同じ形の順路。

    Returns
    -------
    tuple
        (空で走る距離の合計 m, 車ごとの量 kg の並び, 違反の並び)。
    """
    problems, empty, loads, done = [], 0, [], []
    for number, legs in enumerate(plan, 1):
        here, load = data.depot, 0
        for a, b, e, collect in legs:
            r = data.roads[e]
            if a != here or {a, b} != {r.a, r.b}:
                problems.append(f"{number}号車の順路が{data.name(e)}で途切れる")
            if collect:
                done.append(e)
                load += r.kg
            else:
                empty += r.meters
            here = b
        if here != data.depot:
            problems.append(f"{number}号車が工場に戻らない")
        if load > data.capacity:
            problems.append(f"{number}号車が{load - data.capacity}kg積みすぎる")
        loads.append(load)
    if sorted(done) != data.jobs:
        problems.append("集める道の過不足がある")
    if sum(bool(legs) for legs in plan) > data.trucks:
        problems.append(f"車が{len(plan)}台要る")
    return empty, loads, problems


def minutes(data, legs):
    """1台の順路の所要時間（分）。集めながら走る時間と、空で走る時間の合計。"""
    return sum(
        0.06 * data.roads[e].meters / (data.collect_kmh if collect else data.drive_kmh)
        for _, _, e, collect in legs
    )


def by_hand(data):
    """今のやり方。いる所から一番近い、まだ積める道へ行き、積める道がなくなったら戻る。

    Returns
    -------
    list of list
        車ごとの順路。台数の上限は見ないので、data.trucks より多くなることがある。
    """
    graph = network(data)
    far = dict(nx.all_pairs_dijkstra_path_length(graph, weight="meters"))
    path = dict(nx.all_pairs_dijkstra_path(graph, weight="meters"))
    left, plan = [e for e in data.jobs if data.roads[e].kg <= data.capacity], []

    def drive(legs, a, b):
        for p, q in pairwise(path[a][b]):
            legs.append((p, q, min(graph[p][q], key=lambda e: data.roads[e].meters), False))

    while left:
        legs, here, load = [], data.depot, 0
        while True:
            fits = [
                (far[here][i], e, i)
                for e in left
                if load + data.roads[e].kg <= data.capacity
                for i in (data.roads[e].a, data.roads[e].b)
            ]
            if not fits:
                break
            _, e, i = min(fits)
            drive(legs, here, i)
            here = data.roads[e].b if i == data.roads[e].a else data.roads[e].a
            legs.append((i, here, e, True))
            load += data.roads[e].kg
            left.remove(e)
        drive(legs, here, data.depot)
        plan.append(legs)
    return plan


def fewest(data):
    """量の合計だけから分かる、必要な台数の下限。"""
    return math.ceil(sum(r.kg for r in data.roads) / data.capacity)
