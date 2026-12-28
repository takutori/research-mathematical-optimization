"""塗装ラインで、どの色から順に塗るかを決める。入口は solve。"""

import csv
import json
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import gurobipy as gp
import networkx as nx
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("特別洗浄を認める", "色を翌日に回す")


@dataclass(frozen=True)
class Color:
    """色。

    hue は色味、lightness は明るさ（0が黒、100が白）、metallic はメタリックかどうか、
    minutes は塗る時間（分）。
    """

    name: str
    hue: str
    lightness: int
    metallic: bool
    minutes: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    last は前日の最後の色、colors は今日塗る色。wash[i][j] は、点 i の次に点 j を塗るときの
    洗浄の時間（分）で、None はその順で塗れないことを表す。0番は、行では前日の最後の色、
    列では終業時の洗浄。k番（k は1以上）は colors[k-1]。
    special は、塗れない順でも塗れるようにする特別洗浄の時間（分）。
    """

    last: Color
    colors: tuple
    wash: tuple
    special: int

    def name(self, i):
        """点の番号から名前を得る。"""
        return self.colors[i - 1].name if i else f"前日の{self.last.name}"


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。order は塗る色の番号の並び。value は洗浄の時間の合計（分）、
    bound はその下界、amount は緩めた量、cuts は足した部分巡回路除去の式の数、seconds は時間（秒）。
    """

    status: str
    order: tuple = ()
    value: int | None = None
    bound: float | None = None
    amount: int | None = None
    cuts: int = 0
    seconds: float = 0.0


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        色がない、名前が重複している、表の大きさや時間が正しくないとき。
    """
    size = len(data.colors) + 1
    if size < 2:
        raise ValueError("塗る色がありません")
    if len({v.name for v in data.colors}) != size - 1:
        raise ValueError("色の名前が重複しています")
    if len(data.wash) != size or any(len(row) != size for row in data.wash):
        raise ValueError("洗浄時間の表の大きさが、色の数と合いません")
    for i, row in enumerate(data.wash):
        if any(v is not None and v < 0 for j, v in enumerate(row) if i != j):
            raise ValueError("洗浄時間は0以上にしてください")
    if data.special < 0 or any(v.minutes < 0 for v in data.colors):
        raise ValueError("特別洗浄と塗る時間は0以上にしてください")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        colors.csv、wash.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """
    with (folder / "colors.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = [
            Color(
                r["name"],
                r["hue"],
                int(r["lightness"]),
                r["metallic"] == "1",
                int(r["minutes"] or 0),
            )
            for r in csv.DictReader(f)
        ]
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    last = [v for v in rows if v.name == settings["last_color"]]
    if len(last) != 1:
        raise ValueError("前日の最後の色が、色の一覧にありません")
    colors = tuple(v for v in rows if v is not last[0])
    with (folder / "wash.csv").open(encoding="utf-8-sig", newline="") as f:
        table = {r["from"]: r for r in csv.DictReader(f)}
    try:
        wash = tuple(
            tuple(
                int(text) if (text := table[a][b]) else None
                for b in ("終業時", *(v.name for v in colors))
            )
            for a in (last[0].name, *(v.name for v in colors))
        )
    except KeyError as error:
        raise ValueError(f"洗浄時間の表に {error} がありません") from error
    data = Data(last[0], colors, wash, settings["special_minutes"])
    check(data)
    return data


def arcs_of(data, forbidden=False):
    """続けて塗れる組と、その洗浄の時間を返す。

    Parameters
    ----------
    data : Data
        入力。
    forbidden : bool
        True なら、塗れない組も、特別洗浄の時間で加える。

    Returns
    -------
    dict of tuple to int
        (前の点, 次の点) から分への対応。
    """
    size = len(data.colors) + 1
    return {
        (i, j): data.special if data.wash[i][j] is None else data.wash[i][j]
        for i in range(size)
        for j in range(size)
        if i != j and (forbidden or data.wash[i][j] is not None)
    }


def loops(step):
    """「次の点」の対応を、輪ごとに分ける。

    Parameters
    ----------
    step : dict of int to int
        点から次の点への対応。

    Returns
    -------
    list of list of int
        輪ごとの、点の並び。
    """
    left, found = set(step), []
    while left:
        ring, here = [], min(left)
        while here in left:
            left.remove(here)
            ring.append(here)
            here = step[here]
        found.append(ring)
    return found


def add_potential(m, x, n):
    """訪れる順番の番号の条件（ポテンシャル定式化）を、最初からすべて加える。"""
    u = m.addVars(n, ub=n - 1)
    m.addConstr(u[0] == 0)
    m.addConstrs(u[i] >= 1 for i in range(1, n))
    m.addConstrs(u[i] + 1 - (n - 1) * (1 - x[i, j]) <= u[j] for i, j in x if j)


def solve(data, relax=None, limit_s=30, potential=False):
    """洗浄の時間の合計が最小になる、塗る順を求める。

    輪が分かれた答えが出るたびに、その輪を禁止する式を足す（分枝カット法）。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        RELAX のどれか。指定すると、その条件を緩める量を最小にし、その中で洗浄を最短にする。
    limit_s : float
        求解の制限時間（秒）。
    potential : bool
        True なら、式を後から足す代わりに、ポテンシャル定式化を使う。比較用。

    Returns
    -------
    Result
        塗る順。緩めたときは amount に最小の量が入る。
    """
    check(data)
    n, cost = len(data.colors) + 1, arcs_of(data, relax == "特別洗浄を認める")
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.TimeLimit, m.Params.MIPGap, m.Params.MIPGapAbs = limit_s, 0, 0.5
        m.Params.Threads, m.Params.Seed = 4, 1
        x = m.addVars(cost, vtype=GRB.BINARY)
        y = m.addVars(n, lb=0 if relax == "色を翌日に回す" else 1, ub=1, vtype=GRB.BINARY)
        m.addConstr(y[0] == 1)
        m.addConstrs(x.sum(i, "*") == y[i] for i in range(n))
        m.addConstrs(x.sum("*", i) == y[i] for i in range(n))
        minutes = gp.quicksum(cost[a] * x[a] for a in cost)
        amount = {
            None: gp.LinExpr(),
            "特別洗浄を認める": gp.quicksum(x[i, j] for i, j in cost if data.wash[i][j] is None),
            "色を翌日に回す": n - y.sum(),
        }[relax]
        # 洗浄の合計は、どう並べてもこの重みより小さいので、緩める量が必ず優先される。
        weight = n * max(cost.values(), default=0) + 1
        m.setObjective(weight * amount + minutes, GRB.MINIMIZE)
        cuts = 0

        def forbid(model, where):
            """見つかった整数解が輪に分かれていたら、出発点のない輪を禁止する。"""
            nonlocal cuts
            if where != GRB.Callback.MIPSOL:
                return
            value = model.cbGetSolution(x)
            for ring in loops({i: j for (i, j), v in value.items() if v > 0.5}):
                if 0 not in ring:
                    inside = gp.quicksum(x[i, j] for i in ring for j in ring if (i, j) in x)
                    # 全部を塗るときは y が1なので、右辺は（輪の点の数 − 1）になる。
                    model.cbLazy(inside <= gp.quicksum(y[i] for i in ring[1:]))
                    cuts += 1

        if potential:
            add_potential(m, x, n)
            m.optimize()
        else:
            m.Params.LazyConstraints = 1
            m.optimize(forbid)
        seconds = m.Runtime
        if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", cuts=cuts, seconds=seconds)
        if not m.SolCount:
            return Result("未確定", cuts=cuts, seconds=seconds)
        step = {i: j for i, j in cost if x[i, j].X > 0.5}
        ring = next(r for r in loops(step) if r[0] == 0)
        return Result(
            "最適" if m.Status == GRB.OPTIMAL else "未確定",
            tuple(ring[1:]),
            sum(cost[a] for a in step.items()),
            None if relax else m.ObjBound,
            round(amount.getValue()) if relax else None,
            cuts,
            seconds,
        )


def bound(data, method):
    """整数の条件を外したときの、洗浄の時間の合計（下界）を求める。

    Parameters
    ----------
    data : Data
        入力。
    method : str
        「割当」は輪の条件なし、「ポテンシャル」は番号の条件を足したもの、
        「部分巡回路除去」は、破られた式を最小カットで見つけて、なくなるまで足したもの。

    Returns
    -------
    float or None
        下界（分）。解がなければ None。
    """
    n, cost = len(data.colors) + 1, arcs_of(data)
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        x = m.addVars(cost, ub=1, obj=cost)
        m.addConstrs(x.sum(i, "*") == 1 for i in range(n))
        m.addConstrs(x.sum("*", i) == 1 for i in range(n))
        if method == "ポテンシャル":
            add_potential(m, x, n)
        while True:
            m.optimize()
            if m.Status != GRB.OPTIMAL:
                return None
            if method != "部分巡回路除去":
                return m.ObjVal
            graph = nx.DiGraph()
            graph.add_nodes_from(range(n))
            graph.add_edges_from((i, j, {"capacity": x[i, j].X}) for i, j in cost if x[i, j].X > 0)
            groups = set()
            for k in range(1, n):
                flow, (_, side) = nx.minimum_cut(graph, 0, k)
                if flow < 1 - 1e-6:
                    groups.add(frozenset(side))
            if not groups:
                return m.ObjVal
            for s in groups:
                m.addConstr(gp.quicksum(x[i, j] for i, j in cost if j in s and i not in s) >= 1)


def audit(data, order, special=False):
    """塗る順を、入力の表だけを使って計算し直す。

    Parameters
    ----------
    data : Data
        入力。
    order : sequence of int
        塗る色の番号の並び。
    special : bool
        True なら、塗れない組を、特別洗浄の時間で認める。

    Returns
    -------
    tuple
        (洗浄の時間の合計, 切り替えごとの (前, 次, 分) の並び, 違反の並び)。
    """
    steps, problems = [], []
    for i, j in pairwise([0, *order, 0]):
        minutes = data.wash[i][j]
        if minutes is None:
            minutes = data.special
            if not special:
                problems.append(f"{data.name(i)}の次に{data.name(j)}は塗れない")
        steps.append((i, j, minutes))
    if sorted(order) != list(range(1, len(data.colors) + 1)):
        problems.append("塗らない色か、2回塗る色がある")
    return sum(v for _, _, v in steps), steps, problems


def by_rule(data):
    """今のやり方。ソリッドを明るい順、次にメタリックを明るい順に並べ、塗れる色を先頭から選ぶ。

    Returns
    -------
    tuple of int or None
        塗る順。途中で塗れる色がなくなれば None。
    """
    left = sorted(
        range(1, len(data.colors) + 1),
        key=lambda k: (data.colors[k - 1].metallic, -data.colors[k - 1].lightness, k),
    )
    order, here = [], 0
    while left:
        ready = [k for k in left if data.wash[here][k] is not None]
        if not ready:
            return None
        here = ready[0]
        order.append(here)
        left.remove(here)
    return tuple(order) if data.wash[here][0] is not None else None
