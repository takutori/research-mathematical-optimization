"""指定された道をすべて点検して戻る、余分な走行の最も短い回り方を求める。入口は solve。"""

import csv
import json
from collections import Counter
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

import gurobipy as gp
import networkx as nx
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("時間を延ばす", "別の日に回す")


@dataclass(frozen=True)
class Road:
    """2か所を結ぶ道。

    a と b は両端の場所の番号、meters は長さ（m）、inspect は点検する道かどうか、
    open は通れるかどうか。どちらの向きにも走れる。
    """

    a: int
    b: int
    meters: int
    inspect: bool
    open: bool = True


@dataclass(frozen=True)
class Data:
    """入力データ。

    places は (名前, x, y) の並びで、x と y は地図の位置（km）。office は事務所の番号。
    drive_kmh は通り抜けるだけのときの速さ、inspect_kmh は点検するときの速さ（km/時）、
    limit は出発から戻るまでの時間の上限（分）。
    """

    places: tuple
    roads: tuple
    office: int
    drive_kmh: float
    inspect_kmh: float
    limit: float

    def name(self, e):
        """道の番号から「両端の名前」を得る。"""
        return f"{self.places[self.roads[e].a][0]}-{self.places[self.roads[e].b][0]}"

    def minutes(self, inspected_m, extra_m):
        """点検する距離と、余分に走る距離（m）から、かかる時間（分）を求める。"""
        return 0.06 * (inspected_m / self.inspect_kmh + extra_m / self.drive_kmh)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。inspected は点検する道の番号、extra は道の番号から
    余分に走る回数への対応、extra_m は余分に走る距離（m）、minutes は所要時間（分）、
    bound は目的の下界、amount は緩めた量、cuts は途中で足した連結の式の数、
    seconds は求解の時間（秒）。
    """

    status: str
    inspected: tuple = ()
    extra: dict | None = None
    extra_m: int | None = None
    minutes: float | None = None
    bound: float | None = None
    amount: float | None = None
    cuts: int = 0
    seconds: float = 0.0


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        名前の重複、存在しない場所、正でない長さや速さなどがあるとき。
    """
    count = len(data.places)
    if len({p[0] for p in data.places}) != count:
        raise ValueError("場所の名前が重複しています")
    if not 0 <= data.office < count:
        raise ValueError("事務所の場所がありません")
    if not data.roads:
        raise ValueError("道がありません")
    for r in data.roads:
        if not (0 <= r.a < count and 0 <= r.b < count) or r.a == r.b:
            raise ValueError("道の両端は、違う二つの場所にしてください")
        if r.meters <= 0:
            raise ValueError("道の長さは正の数にしてください")
    if min(data.drive_kmh, data.inspect_kmh) <= 0 or data.limit < 0:
        raise ValueError("速さは正、時間の上限は0以上にしてください")


def read_data(folder=ROOT):
    """案件のフォルダから、毎日の重点点検の入力を読む。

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
                Road(
                    number[r["from"]],
                    number[r["to"]],
                    int(r["meters"]),
                    r["inspect"] == "1",
                    r["open"] == "1",
                )
                for r in csv.DictReader(f)
            )
        office = number[s["office"]]
    except KeyError as error:
        raise ValueError(f"場所の表に {error} がありません") from error
    data = Data(places, roads, office, s["drive_kmh"], s["inspect_kmh"], s["limit_minutes"])
    check(data)
    return data


def all_roads(data, limit=None):
    """通れる道をすべて点検する条件に変える。limit は時間の上限（分）。省けば settings.json の値。"""
    if limit is None:
        text = (ROOT / "settings.json").read_text(encoding="utf-8")
        limit = json.loads(text)["limit_minutes_all"]
    return replace(data, roads=tuple(replace(r, inspect=r.open) for r in data.roads), limit=limit)


def network(data, keep=lambda e: True):
    """通れる道のうち、keep(道の番号) が真のものだけで、グラフを作る。場所はすべて入れる。"""
    graph = nx.MultiGraph()
    graph.add_nodes_from(range(len(data.places)))
    for e, r in enumerate(data.roads):
        if r.open and keep(e):
            graph.add_edge(r.a, r.b, key=e, meters=r.meters)
    return graph


def islands(data, edges):
    """道の番号の集まりを、つながったかたまりに分け、事務所を含まないものを返す。

    Returns
    -------
    list of tuple
        (場所の集合, そのかたまりにある道の番号の並び)。
    """
    graph = nx.Graph((data.roads[e].a, data.roads[e].b) for e in edges)
    graph.add_node(data.office)
    return [
        (group, [e for e in edges if data.roads[e].a in group])
        for group in nx.connected_components(graph)
        if data.office not in group
    ]


def causes_of(data):
    """答えがない原因のうち、通行止めによるものを、道のグラフだけで調べる。"""
    reach = nx.node_connected_component(network(data), data.office)
    found = []
    for e, r in enumerate(data.roads):
        if r.inspect and not r.open:
            found.append(f"{data.name(e)}は、点検する道なのに通行止め")
        elif r.inspect and r.a not in reach:
            found.append(f"{data.name(e)}には、通行止めのため事務所から行けない")
    return found


def solve(data, relax=None, limit_s=30, continuous=False, strong=True):
    """指定の道をすべて点検して事務所に戻る、余分な走行の最も短い回り方を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        「時間を延ばす」なら、時間の上限を外し、超える分数を amount に入れる。
        「別の日に回す」なら、上限を守れるように、今日は点検しない道の本数を最小にする。
    limit_s : float
        求解の制限時間（秒）。
    continuous : bool
        True なら、整数の条件を外したときの下界（m）だけを、連結の式も足しながら求める。
    strong : bool
        True なら、答えの変わらない強い式（奇数の点と、離れたかたまりの式）を初めに加える。

    Returns
    -------
    Result
        点検する道と、余分に走る回数。
    """
    check(data)
    postpone = relax == "別の日に回す"
    if not postpone and causes_of(data):
        return Result("実行不能")
    roads = data.roads
    usable = [e for e, r in enumerate(roads) if r.open]
    need = [e for e in usable if roads[e].inspect]
    at = [[] for _ in data.places]
    for e in usable:
        at[roads[e].a].append(e)
        at[roads[e].b].append(e)
    kind = GRB.CONTINUOUS if continuous else GRB.INTEGER
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.TimeLimit, m.Params.MIPGap, m.Params.MIPGapAbs = limit_s, 0, 0.5
        m.Params.Threads, m.Params.Seed, m.Params.LazyConstraints = 4, 1, 1
        x = m.addVars(usable, vtype=kind)
        y = m.addVars(need, lb=0 if postpone else 1, ub=1, vtype=kind)
        w = m.addVars(len(data.places), vtype=kind)

        def passes(edges):
            """edges を通る回数の合計。点検で通る1回も数える。"""
            return gp.quicksum(x[e] for e in edges) + gp.quicksum(y[e] for e in edges if e in y)

        def around(group):
            """場所の集まり group の、内と外を結ぶ道。"""
            return [e for e in usable if (roads[e].a in group) != (roads[e].b in group)]

        m.addConstrs(passes(at[i]) == 2 * w[i] for i in range(len(at)))
        if strong and not postpone:
            for i, edges in enumerate(at):
                if sum(e in y for e in edges) % 2:
                    m.addConstr(gp.quicksum(x[e] for e in edges) >= 1, name=f"odd{i}")
            for group, _ in islands(data, need):
                m.addConstr(gp.quicksum(x[e] for e in around(group)) >= 2)
        extra = gp.quicksum(roads[e].meters * x[e] for e in usable)
        inspected = gp.quicksum(roads[e].meters * y[e] for e in need)
        if postpone:
            m.addConstr(data.minutes(inspected, extra) <= data.limit)
            # 余分に走る距離は上限の時間で走れる距離を超えないので、1本の差のほうが必ず重い。
            weight = data.limit * data.drive_kmh / 0.06 + 1
            m.setObjective(weight * (len(need) - y.sum()) + extra, GRB.MINIMIZE)
        else:
            m.setObjective(extra, GRB.MINIMIZE)
        cuts = 0

        def broken(xs, ys):
            """事務所から離れたかたまりを探し、破られた連結の式を返す。"""
            used = [e for e in usable if xs[e] > 0.5 or (e in ys and ys[e] > 0.5)]
            for group, inside in islands(data, used):
                done = [e for e in inside if e in ys and ys[e] > 0.5]
                if done:
                    yield passes(around(group)) >= 2 * y[done[0]]

        def callback(model, where):
            nonlocal cuts
            if where == GRB.Callback.MIPSOL:
                for cut in broken(model.cbGetSolution(x), model.cbGetSolution(y)):
                    model.cbLazy(cut)
                    cuts += 1
            elif where == GRB.Callback.MIPNODE and strong and not postpone:
                first = model.cbGet(GRB.Callback.MIPNODE_NODCNT) == 0
                if not first or model.cbGet(GRB.Callback.MIPNODE_STATUS) != GRB.OPTIMAL:
                    return
                # 小数の解でも、細い線を無視して離れたかたまりを探し、破られた式を足す。
                xs, seen = model.cbGetNodeRel(x), set()
                for level in (0.01, 0.3, 0.6):
                    joined = [e for e in usable if e in y or xs[e] > level]
                    for group, inside in islands(data, joined):
                        # 点検する道のないかたまりには、行かなくてよい。
                        if frozenset(group) in seen or not any(e in y for e in inside):
                            continue
                        edges = around(group)
                        if sum(xs[e] for e in edges) < 1.99:
                            seen.add(frozenset(group))
                            model.cbCut(gp.quicksum(x[e] for e in edges) >= 2)
                            cuts += 1

        if continuous:
            m.optimize()
            return Result("最適", bound=m.ObjVal, seconds=m.Runtime)
        if not postpone:
            # 今のやり方の順路を最初の解にする。時間切れでも、必ず計画を返せる。
            start = Counter(e for _, _, e, inspect in by_hand(data) if not inspect)
            for e in usable:
                x[e].Start = start[e]
        m.optimize(callback)
        seconds = m.Runtime
        if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", cuts=cuts, seconds=seconds)
        if not m.SolCount:
            return Result("未確定", cuts=cuts, seconds=seconds)
        done = tuple(e for e in need if y[e].X > 0.5)
        times = {e: round(x[e].X) for e in usable if x[e].X > 0.5}
        for _, inside in islands(data, [*done, *times]):
            for e in inside:
                times.pop(e, None)
        bound, status = m.ObjBound, m.Status
    extra_m = sum(roads[e].meters * k for e, k in times.items())
    minutes = data.minutes(sum(roads[e].meters for e in done), extra_m)
    amount = None
    if postpone:
        amount = len(need) - len(done) + sum(r.inspect and not r.open for r in roads)
    elif relax:
        amount = max(minutes - data.limit, 0)
    state = "最適" if status == GRB.OPTIMAL else "未確定"
    if state == "最適" and relax is None and minutes > data.limit + 1e-6:
        state = "実行不能"
    return Result(state, done, times, extra_m, minutes, bound, amount, cuts, seconds)


def postman(data):
    """点検する道がつながっているとき、奇数の点の最小費用マッチングで解く。

    奇数の点どうしを最短路で結んだグラフで、最小費用の完全マッチングを求め、
    選んだ最短路をもう1回ずつ走る。事務所に、点検する道が触れていなければならない。

    Returns
    -------
    dict or None
        道の番号から、余分に走る回数への対応。点検する道がつながっていなければ None。
    """
    need = [e for e, r in enumerate(data.roads) if r.inspect]
    if causes_of(data) or islands(data, need):
        return None
    degree = Counter(i for e in need for i in (data.roads[e].a, data.roads[e].b))
    odd = [i for i, d in degree.items() if d % 2]
    graph, complete, paths = network(data), nx.Graph(), {}
    for i in odd:
        far, path = nx.single_source_dijkstra(graph, i, weight="meters")
        for j in odd:
            if i < j:
                complete.add_edge(i, j, weight=far[j])
                paths[i, j] = path[j]
    times = Counter()
    for i, j in nx.min_weight_matching(complete):
        walk = paths[min(i, j), max(i, j)]
        for a, b in pairwise(walk):
            times[min(graph[a][b], key=lambda e: data.roads[e].meters)] += 1
    # 同じ道を2回足しても偶奇は変わらないので、2回分は外せる。
    return {e: k % 2 for e, k in times.items() if k % 2}


def route(data, inspected, extra):
    """点検と余分な走行の回数から、事務所を出て戻る順路を1本作る（Euler閉路）。

    Parameters
    ----------
    data : Data
        入力。
    inspected : sequence of int
        点検する道の番号。
    extra : dict of int to int
        道の番号から、余分に走る回数への対応。

    Returns
    -------
    list of tuple
        (出る場所, 着く場所, 道の番号, 点検するか)。最初に通るときに点検する。
    """
    graph = nx.MultiGraph()
    graph.add_node(data.office)
    for e, k in (Counter(inspected) + Counter(extra)).items():
        for copy in range(k):
            graph.add_edge(data.roads[e].a, data.roads[e].b, key=(e, copy))
    if not graph.number_of_edges():
        return []
    legs, left = [], set(inspected)
    for a, b, (e, _) in nx.eulerian_circuit(graph, source=data.office, keys=True):
        legs.append((a, b, e, e in left))
        left.discard(e)
    return legs


def audit(data, legs):
    """順路を先頭からたどり、時間を計算して、要望に反する点を並べる。求解のモデルは使わない。

    Returns
    -------
    tuple
        (余分に走る距離 m, 所要時間 分, 違反の並び)。
    """
    problems, here, done = [], data.office, []
    spent = {True: 0, False: 0}
    for a, b, e, inspect in legs:
        r = data.roads[e]
        if a != here or {a, b} != {r.a, r.b}:
            problems.append(f"{data.name(e)}で順路が途切れる")
        if not r.open:
            problems.append(f"{data.name(e)}は通行止め")
        if inspect:
            done.append(e)
        spent[inspect] += r.meters
        here = b
    if here != data.office:
        problems.append("事務所に戻らない")
    if sorted(done) != [e for e, r in enumerate(data.roads) if r.inspect]:
        problems.append("点検する道の過不足がある")
    minutes = data.minutes(spent[True], spent[False])
    if minutes > data.limit + 1e-6:
        problems.append(f"時間の上限を{minutes - data.limit:.1f}分超える")
    return spent[False], minutes, problems


def by_hand(data):
    """今のやり方。いつも、いる所から一番近い未点検の道へ行き、終わったら戻る。

    Returns
    -------
    list of tuple or None
        route と同じ形の順路。行けない道があれば None。
    """
    if causes_of(data):
        return None
    graph, here, legs = network(data), data.office, []
    left = [e for e, r in enumerate(data.roads) if r.inspect]

    def drive(path):
        for a, b in pairwise(path):
            legs.append((a, b, min(graph[a][b], key=lambda e: data.roads[e].meters), False))

    while left:
        far, path = nx.single_source_dijkstra(graph, here, weight="meters")
        _, e, start = min((far[i], e, i) for e in left for i in (data.roads[e].a, data.roads[e].b))
        drive(path[start])
        here = data.roads[e].b if start == data.roads[e].a else data.roads[e].a
        legs.append((start, here, e, True))
        left.remove(e)
    drive(nx.dijkstra_path(graph, here, data.office, weight="meters"))
    return legs
