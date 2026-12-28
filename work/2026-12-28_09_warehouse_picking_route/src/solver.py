"""倉庫で、棚から品物を集める順番を決める。入口は solve。"""

import csv
import json
from dataclasses import dataclass, field
from functools import cached_property
from itertools import combinations, pairwise
from pathlib import Path

import gurobipy as gp
import networkx as nx
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
DESK = ("角", 1, 0)


@dataclass(frozen=True)
class Pick:
    """集める品物。aisle は通路の番号、bay は棚の番号（どちらも1から）、heavy は重い品かどうか。"""

    item: str
    aisle: int
    bay: int
    heavy: bool

    @property
    def spot(self):
        """倉庫のグラフの点。"""
        return ("棚", self.aisle, self.bay)


@dataclass(frozen=True)
class Data:
    """入力データ。

    aisles は通路の数、bays は通路1本の棚の数、aisle_m は隣の通路までの距離（m）、
    bay_m は隣の棚までの距離（m）、middle は真ん中の横の通路の手前にある棚の番号（0ならなし）。
    blocked は通れない所で、(通路, 棚の番号 b) が、棚 b と b+1 の間を表す。
    heavy_first が True なら、重い品をすべて集めてから、軽い品を集める。
    """

    aisles: int
    bays: int
    aisle_m: int
    bay_m: int
    middle: int
    picks: tuple
    blocked: tuple = ()
    heavy_first: bool = True

    @cached_property
    def graph(self):
        """通れる所だけを枝にした、倉庫のグラフ。枝の長さは m。"""
        return floor(self)

    @cached_property
    def stops(self):
        """立ち寄る点の並び。0番が作業台。同じ棚の品は、重い品どうし、軽い品どうしでまとめる。"""
        found = {}
        for p in self.picks:
            found.setdefault((p.spot, p.heavy), []).append(p.item)
        return (Stop(DESK), *(Stop(*key, tuple(items)) for key, items in found.items()))

    @cached_property
    def distance(self):
        """立ち寄る点どうしの、歩く最短の距離（m）。行けない組は入らない。"""
        table, stops = {}, self.stops
        for i, a in enumerate(stops):
            reach = nx.single_source_dijkstra_path_length(self.graph, a.spot)
            table |= {(i, j): reach[b.spot] for j, b in enumerate(stops) if b.spot in reach}
        return table


@dataclass(frozen=True)
class Stop:
    """立ち寄る点。spot は場所、heavy は重い品か、items はそこで集める品。"""

    spot: tuple
    heavy: bool = False
    items: tuple = field(default=())


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。order は立ち寄る点の番号の並び。value は歩く距離（m）、
    bound はその下界、cuts は足した部分巡回路除去の式の数、seconds は時間（秒）。
    """

    status: str
    order: tuple = ()
    value: float | None = None
    bound: float | None = None
    cuts: int = 0
    seconds: float = 0.0


def floor(data):
    """倉庫の通路を、点と枝のグラフにする。

    通路ごとに、手前の角、棚、（あれば真ん中の角、）奥の角を縦につなぎ、角どうしを横につなぐ。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    networkx.Graph
        点は (種類, 通路, 番号)。角の番号は、手前が0、奥が棚の数、真ん中が middle。
    """
    graph, levels = nx.Graph(), sorted({0, data.middle, data.bays})
    for a in range(1, data.aisles + 1):
        line = [(("角", a, 0), 0.0)]
        for b in range(1, data.bays + 1):
            line.append((("棚", a, b), b))
            if b in levels:
                line.append((("角", a, b), b + 0.5))
        for (p, x), (q, y) in pairwise(line):
            graph.add_nodes_from((p, q))
            if (a, int(x)) not in data.blocked:
                graph.add_edge(p, q, weight=(y - x) * data.bay_m)
        for level in levels if a > 1 else ():
            graph.add_edge(("角", a - 1, level), ("角", a, level), weight=data.aisle_m)
    return graph


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        品物がない、名前が重複している、棚の場所や寸法が範囲の外のとき。
    """
    if not data.picks:
        raise ValueError("集める品物がありません")
    if len({p.item for p in data.picks}) != len(data.picks):
        raise ValueError("品物の名前が重複しています")
    if min(data.aisles, data.bays, data.aisle_m, data.bay_m) <= 0:
        raise ValueError("通路と棚の数、寸法は正の数にしてください")
    if not 0 <= data.middle < data.bays:
        raise ValueError("真ん中の横の通路の位置が、棚の範囲の外です")
    for p in data.picks:
        if not (1 <= p.aisle <= data.aisles and 1 <= p.bay <= data.bays):
            raise ValueError(f"{p.item}の棚が、倉庫にありません")
    for a, b in data.blocked:
        if not (1 <= a <= data.aisles and 0 <= b <= data.bays):
            raise ValueError("通れない所の場所が、倉庫にありません")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        picks.csv、blocked.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """
    with (folder / "picks.csv").open(encoding="utf-8-sig", newline="") as f:
        picks = tuple(
            Pick(r["item"], int(r["aisle"]), int(r["bay"]), r["heavy"] == "1")
            for r in csv.DictReader(f)
        )
    with (folder / "blocked.csv").open(encoding="utf-8-sig", newline="") as f:
        blocked = tuple((int(r["aisle"]), int(r["after_bay"])) for r in csv.DictReader(f))
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    data = Data(picks=picks, blocked=blocked, **settings)
    check(data)
    return data


def unreachable(data):
    """作業台から行けない、立ち寄る点の番号を返す。"""
    return [i for i in range(1, len(data.stops)) if (0, i) not in data.distance]


def solve(data, limit_s=30, continuous=False):
    """歩く距離が最短の、集める順番を求める。

    輪が分かれた答えが出るたびに、その輪を禁止する式を足す（分枝カット法）。

    Parameters
    ----------
    data : Data
        入力。
    limit_s : float
        求解の制限時間（秒）。
    continuous : bool
        True なら、輪を禁止する式を入れず、整数の条件も外した値（最初の下界）を求める。

    Returns
    -------
    Result
        集める順番。
    """
    check(data)
    if unreachable(data):
        return Result("実行不能")
    n = len(data.stops)
    if n == 2:
        length = 2 * data.distance[0, 1]
        return Result("最適", (1,), length, length)
    cost = {(i, j): data.distance[i, j] for i, j in combinations(range(n), 2)}
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.TimeLimit, m.Params.MIPGap, m.Params.Threads, m.Params.Seed = limit_s, 0, 4, 1
        x = m.addVars(cost, ub=1, obj=cost, vtype=GRB.CONTINUOUS if continuous else GRB.BINARY)
        m.addConstrs(x.sum(i, "*") + x.sum("*", i) == 2 for i in range(n))
        groups = [[i for i in range(1, n) if data.stops[i].heavy == kind] for kind in (True, False)]
        if data.heavy_first and all(groups):
            heavy, light = groups
            # 輪は、作業台、重い品、軽い品の順に1度ずつ移る。
            m.addConstr(gp.quicksum(x[0, i] for i in heavy) == 1)
            m.addConstr(gp.quicksum(x[min(i, j), max(i, j)] for i in heavy for j in light) == 1)
        cuts = 0

        def forbid(model, where):
            """見つかった整数解が輪に分かれていたら、出発点のない輪を禁止する。"""
            nonlocal cuts
            if where != GRB.Callback.MIPSOL:
                return
            value = model.cbGetSolution(x)
            graph = nx.Graph([e for e, v in value.items() if v > 0.5])
            for ring in nx.connected_components(graph):
                if 0 not in ring:
                    inside = gp.quicksum(x[e] for e in combinations(sorted(ring), 2))
                    model.cbLazy(inside <= len(ring) - 1)
                    cuts += 1

        if continuous:
            m.optimize()
            return Result("下界", bound=m.ObjVal, seconds=m.Runtime)
        m.Params.LazyConstraints = 1
        m.optimize(forbid)
        if not m.SolCount:
            status = "実行不能" if m.Status == GRB.INFEASIBLE else "未確定"
            return Result(status, cuts=cuts, seconds=m.Runtime)
        ring = nx.Graph([e for e in cost if x[e].X > 0.5])
        order = [v for v, _ in nx.find_cycle(ring, 0)][1:]
        # 輪には向きがない。重い品が先になる向き、なければ番号の小さい点から始まる向きにする。
        first, last = data.stops[order[0]].heavy, data.stops[order[-1]].heavy
        if (last and not first) or (first == last and order[0] > order[-1]):
            order.reverse()
        return Result(
            "最適" if m.Status == GRB.OPTIMAL else "未確定",
            tuple(order),
            walk(data, order),
            m.ObjBound,
            cuts,
            m.Runtime,
        )


def walk(data, order):
    """作業台から出て、順に寄り、作業台に戻るまでの距離（m）。"""
    return sum(data.distance[a, b] for a, b in pairwise([0, *order, 0]))


def audit(data, order):
    """集める順番を、倉庫のグラフの上を1歩ずつ歩いて調べ直す。

    Parameters
    ----------
    data : Data
        入力。
    order : sequence of int
        立ち寄る点の番号の並び。

    Returns
    -------
    tuple
        (歩いた距離（m）, 通った点の並び, 違反の並び)。
    """
    path, problems, length = [DESK], [], 0.0
    for a, b in pairwise([0, *order, 0]):
        leg = nx.dijkstra_path(data.graph, data.stops[a].spot, data.stops[b].spot)
        length += sum(data.graph.edges[e]["weight"] for e in pairwise(leg))
        path += leg[1:]
    items = [item for i in order for item in data.stops[i].items]
    if sorted(items) != sorted(p.item for p in data.picks):
        problems.append("集めていない品か、2回集める品がある")
    kinds = [data.stops[i].heavy for i in order]
    if data.heavy_first and kinds != sorted(kinds, reverse=True):
        problems.append("軽い品の後に、重い品を集めている")
    return length, path, problems


def s_shape(data):
    """今のやり方。品のある通路を1本ずつ、行きと帰りの向きを交互に変えて回る（S字）。

    重い品を先に集める決まりなら、重い品、軽い品の順に、S字を2回行う。

    Returns
    -------
    tuple of int or None
        立ち寄る順。行けない品があれば None。
    """
    if unreachable(data):
        return None
    order = []
    for kinds in ((True,), (False,)) if data.heavy_first else ((True, False),):
        chosen = [i for i in range(1, len(data.stops)) if data.stops[i].heavy in kinds]
        aisles = sorted({data.stops[i].spot[1] for i in chosen})
        for k, a in enumerate(aisles):
            here = [i for i in chosen if data.stops[i].spot[1] == a]
            order += sorted(here, key=lambda i: data.stops[i].spot[2], reverse=k % 2 == 1)
    return tuple(order)
