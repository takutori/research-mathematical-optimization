"""直送の便を1日で回れる輪に組み合わせ、空で走る距離を最小にする。入口は solve。"""

import csv
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import gurobipy as gp
import networkx as nx
import numpy as np
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = 1800  # 一度に Gurobi へ渡す輪の数の上限（制限版は2,000変数まで）
BREAK_EVERY, BREAK = 240, 30  # 運転4時間ごとに30分の休憩


@dataclass(frozen=True)
class Load:
    """便の種類。shipper は荷主、a から b へ、1日に count 台分の荷物を運ぶ。"""

    shipper: str
    a: int
    b: int
    count: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    places は (名前, x, y) の並びで、x と y は地図の位置（km）。km[i][j] は i から j への
    道のり（km）。trucks は使える車の台数、speed は速さ（km/時）、handling は1便の
    積み降ろしの時間（分）、drive_limit と duty_limit は、1台の1日の運転時間と
    拘束時間の上限（分）。
    """

    places: tuple
    km: tuple
    loads: tuple
    trucks: int
    speed: float
    handling: float
    drive_limit: float
    duty_limit: float

    def name(self, k):
        """便の番号から「発地→着地」を得る。"""
        return f"{self.places[self.loads[k].a][0]}→{self.places[self.loads[k].b][0]}"


@dataclass(frozen=True)
class Loop:
    """1台が1日で回る輪。

    order は運ぶ便の番号の順、empty は空で走る距離、loaded は荷物を積んで走る距離（km）。
    """

    order: tuple
    empty: int
    loaded: int


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。loops は (輪, 台数) の並び、outside は外に頼む便の
    番号から台数への対応、empty は空で走る距離の合計（km）、trucks は使う台数、
    bound は空で走る距離の下界（km）、pool は書き出した輪の数、used は整数計画に入れた
    輪の数、seconds は求解の時間（秒）。
    """

    status: str
    loops: tuple = ()
    outside: dict | None = None
    empty: int | None = None
    trucks: int | None = None
    bound: float | None = None
    pool: int = 0
    used: int = 0
    seconds: float = 0.0


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        名前の重複、表の大きさの不一致、発地と着地が同じ便、負の数などがあるとき。
    """
    size = len(data.places)
    if len({p[0] for p in data.places}) != size:
        raise ValueError("地点の名前が重複しています")
    if len(data.km) != size or any(len(row) != size for row in data.km):
        raise ValueError("距離の表の大きさが、地点の数と合いません")
    if any((data.km[i][j] <= 0) != (i == j) for i in range(size) for j in range(size)):
        raise ValueError("距離は、同じ地点なら0、違う地点なら正の数にしてください")
    for v in data.loads:
        if not (0 <= v.a < size and 0 <= v.b < size) or v.a == v.b or v.count < 0:
            raise ValueError(f"{v.shipper}：発地、着地、台数を確かめてください")
    if data.trucks < 0 or data.speed <= 0 or data.handling < 0:
        raise ValueError("台数と積み降ろしの時間は0以上、速さは正の数にしてください")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        places.csv、distances.csv、loads.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """

    def rows(name):
        with (folder / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    places = tuple((r["name"], float(r["x_km"]), float(r["y_km"])) for r in rows("places.csv"))
    number = {p[0]: i for i, p in enumerate(places)}
    table = {r["from"]: r for r in rows("distances.csv")}
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        km = tuple(tuple(int(table[a][b]) for b in number) for a in number)
        loads = tuple(
            Load(r["shipper"], number[r["from"]], number[r["to"]], int(r["count"]))
            for r in rows("loads.csv")
        )
    except KeyError as error:
        raise ValueError(f"地点の表か距離の表に {error} がありません") from error
    data = Data(
        places,
        km,
        loads,
        s["trucks"],
        s["speed_kmh"],
        s["handling_minutes"],
        s["drive_limit_minutes"],
        s["duty_limit_minutes"],
    )
    check(data)
    return data


def times(data, km, count):
    """走る距離 km（km）と便の数 count から、(運転時間, 拘束時間) を分で求める。

    拘束時間は、運転、積み降ろし、休憩の合計。休憩は、運転4時間ごとに30分とする。
    """
    drive = 60 * km / data.speed
    rests = max(math.ceil(drive / BREAK_EVERY - 1e-9) - 1, 0)
    return drive, drive + data.handling * count + BREAK * rests


def within(data, km, count):
    """1日の上限に収まるか。ちょうどは認める。"""
    drive, duty = times(data, km, count)
    return drive <= data.drive_limit + 1e-9 and duty <= data.duty_limit + 1e-9


def flow(data):
    """1日の上限を考えず、地点ごとの出入りの本数をそろえる、最小の空走行を求める。

    Returns
    -------
    tuple
        (空で走る距離の合計 km, (出る地点, 着く地点) から台数への対応)。
    """
    graph = nx.DiGraph()
    # 着いた車が余る地点は供給（負の需要）、出す車が足りない地点は需要になる。
    lack = Counter()
    for v in data.loads:
        lack[v.a] += v.count
        lack[v.b] -= v.count
    for i in range(len(data.places)):
        graph.add_node(i, demand=lack[i])
    for i in range(len(data.places)):
        for j in range(len(data.places)):
            if i != j:
                graph.add_edge(i, j, weight=data.km[i][j])
    cost, moves = nx.network_simplex(graph)
    return cost, {(i, j): n for i, row in moves.items() for j, n in row.items() if n}


def pieces(data, moves):
    """便と空走行を合わせた動きを、つながったかたまりに分ける。1つなら、1台で全部をたどれる。"""
    graph = nx.Graph((v.a, v.b) for v in data.loads if v.count)
    graph.add_edges_from(moves)
    return [sorted(group) for group in nx.connected_components(graph)]


def loops_of(data):
    """1日の上限に収まる輪を、すべて書き出す。

    同じ便の組合せなら、空走行の最も短い順番だけを残す。便の数と積んで走る距離は順番に
    よらないので、空走行が最短なら時間も最短になる。

    Returns
    -------
    list of Loop
        輪の並び。
    """
    best, km = {}, data.km
    kinds = [k for k, v in enumerate(data.loads) if v.count]
    # 途中で切るときは、寄り道も含めた最短の距離で、戻るまでの距離を見積もる。
    near = [list(row) for row in km]
    size = range(len(km))
    for m in size:
        for i in size:
            for j in size:
                near[i][j] = min(near[i][j], near[i][m] + near[m][j])

    def extend(order, left, empty, loaded):
        first, last = data.loads[order[0]], data.loads[order[-1]]
        total = empty + km[last.b][first.a]
        if within(data, total + loaded, len(order)):
            key = tuple(sorted(order))
            if key not in best or total < best[key].empty:
                best[key] = Loop(tuple(order), total, loaded)
        for k in kinds:
            # 輪はどこから数えても同じなので、番号が最小の便から始める。
            if k < order[0] or not left[k]:
                continue
            v = data.loads[k]
            go, carry = empty + km[last.b][v.a], loaded + km[v.a][v.b]
            if within(data, go + carry + near[v.b][first.a], len(order) + 1):
                left[k] -= 1
                extend([*order, k], left, go, carry)
                left[k] += 1

    counts = {k: data.loads[k].count for k in kinds}
    for k in kinds:
        v = data.loads[k]
        if within(data, km[v.a][v.b] + near[v.b][v.a], 1):
            counts[k] -= 1
            extend([k], counts, 0, km[v.a][v.b])
            counts[k] += 1
    return list(best.values())


def solve(data, goal="empty", limit_s=30, columns=COLUMNS):
    """1日で回れる輪を選び、すべての便を運ぶ。

    Parameters
    ----------
    data : Data
        入力。
    goal : str
        "empty" は空で走る距離、"trucks" は台数の上限を外したときの台数、
        "outside" は外に頼む便の数を最小にする（同じ数なら、空で走る距離が短いほう）。
    limit_s : float
        整数計画の制限時間（秒）。
    columns : int
        一度に Gurobi へ渡す輪の数の上限。

    Returns
    -------
    Result
        選んだ輪と台数。
    """
    check(data)
    pool = loops_of(data)
    kinds = [k for k, v in enumerate(data.loads) if v.count]
    row = {k: i for i, k in enumerate(kinds)}
    need = np.array([data.loads[k].count for k in kinds], dtype=float)
    parts = np.zeros((len(kinds), len(pool)))
    for r, loop in enumerate(pool):
        for k in loop.order:
            parts[row[k], r] += 1
    empty = np.array([loop.empty for loop in pool], dtype=float)
    cap = float(data.trucks) if goal != "trucks" else float(need.sum())
    costs = np.ones(len(pool)) if goal == "trucks" else empty
    # 外に頼む1便は、どんな空走行の差よりも重くする。
    fine = 1 + need.sum() * 2 * max(map(max, data.km)) if goal == "outside" else None
    model = _Master(parts, costs, need, cap, fine)
    found = model.run(limit_s, columns)
    if found[0] in ("実行不能", "未確定"):
        bound = found[3] if goal == "empty" else None
        return Result(found[0], bound=bound, pool=len(pool), used=found[4], seconds=found[5])
    status, chosen, left, bound, used, seconds = found
    loops = tuple((pool[r], n) for r, n in chosen.items())
    outside = {k: left[row[k]] for k in kinds if left[row[k]]}
    return Result(
        status,
        loops,
        outside,
        sum(loop.empty * n for loop, n in loops),
        sum(n for _, n in loops),
        bound if goal == "empty" else None,
        len(pool),
        used,
        seconds,
    )


class _Master:
    """輪を選ぶ集合分割。輪が多いときは、値段の付け方で、要らない輪を除いてから解く。"""

    def __init__(self, parts, costs, need, cap, fine):
        """parts は (便, 輪) の回数、need は便の台数、cap は車の上限、fine は外に頼む費用。"""
        self.parts, self.costs, self.need, self.cap, self.fine = parts, costs, need, cap, fine

    def build(self, env, use, whole, limit_s, spare=None):
        """輪の番号の並び use だけを使うモデルを作る。spare は、足りない分を許す重い費用。"""
        m = gp.Model(env=env)
        m.Params.TimeLimit, m.Params.MIPGap, m.Params.MIPGapAbs = limit_s, 0, 0.5
        m.Params.Threads, m.Params.Seed = 4, 1
        x = m.addMVar(len(use), obj=self.costs[use], vtype=GRB.INTEGER if whole else "C")
        price = self.fine if self.fine is not None else spare
        kind = GRB.INTEGER if whole else "C"
        s = m.addMVar(len(self.need), obj=price or 0, ub=self.need if price else 0, vtype=kind)
        cover = m.addConstr(self.parts[:, use] @ x + s == self.need)
        limit = m.addConstr(x.sum() <= self.cap)
        return m, x, s, cover, limit

    def run(self, limit_s, columns):
        """(状態, 輪の番号から台数, 外に頼む台数, 下界, 使った輪の数, 秒) を返す。"""
        total, every = 0.0, np.arange(self.parts.shape[1])
        with gp.Env(params={"OutputFlag": 0}) as env:
            use, limit_value = every, None
            if len(every) > columns:
                state, use, limit_value, total = self.reduce(env, columns)
                if state:
                    return state, {}, (), limit_value, len(use), total
            m, x, s, _, _ = self.build(env, use, True, limit_s)
            with m:
                m.optimize()
                total += m.Runtime
                if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
                    return "実行不能", {}, (), None, len(use), total
                if not m.SolCount:
                    return "未確定", {}, (), None, len(use), total
                chosen = {int(use[r]): round(v) for r, v in enumerate(x.X) if v > 0.5}
                left = [round(v) for v in s.X]
                status = "最適" if m.Status == GRB.OPTIMAL else "未確定"
                bound = m.ObjBound
                if limit_value is not None and m.ObjVal > limit_value + 0.5:
                    status, bound = "未確定", min(bound, limit_value)
                return status, chosen, left, bound, len(use), total

    def reduce(self, env, columns):
        """整数の条件を外した問題を列生成で解き、最適解に入り得ない輪を除く。

        Returns
        -------
        tuple
            (終わりなら状態、続けるなら None, 残す輪の番号, 残した範囲で保証できる値の上限, 秒)。
        """
        spare = 1 + 100 * float(self.costs.max()) * float(self.need.sum())
        use = np.argsort(-self.parts.sum(axis=0) + self.costs / self.costs.max())[:300]
        singles = np.flatnonzero(self.parts.sum(axis=0) == 1)
        use, seconds = np.union1d(use, singles), 0.0
        while True:
            m, _, s, cover, limit = self.build(env, use, False, 60, spare)
            with m:
                m.optimize()
                seconds += m.Runtime
                value, short = m.ObjVal, s.X.sum() if self.fine is None else 0
                reduced = self.costs - cover.Pi @ self.parts - limit.Pi
            order = np.argsort(reduced)[:200]
            new = np.setdiff1d(order[reduced[order] < -1e-6], use)
            if not len(new):
                break
            use = np.union1d(use, new)
            if len(use) > columns:
                # 値段の高い輪から捨てる。今の基底に入る輪は、値段が0なので残る。
                use = use[np.argsort(reduced[use])[: columns // 2]]
                use = np.union1d(use, new)
        if short > 1e-6:
            return "実行不能", use, None, seconds
        # まず手元の輪だけで整数解を作り、その値との差より値段の高い輪を除く。
        near = np.argsort(reduced, kind="stable")[:columns]
        m, _, _, _, _ = self.build(env, near, True, 10)
        with m:
            m.optimize()
            seconds += m.Runtime
            upper = m.ObjVal if m.SolCount else None
        if upper is None:
            return "未確定", near, value, seconds
        keep = np.flatnonzero(reduced <= upper - value + 1e-6)
        if len(keep) <= columns:
            return None, keep, None, seconds
        # 入りきらないときは、入れなかった輪の値段の最小値までを保証する。
        return None, near, value + float(np.sort(reduced)[columns]), seconds


def audit(data, found):
    """選んだ輪をたどり、時間と便の過不足を計算して、要望に反する点を並べる。

    Returns
    -------
    tuple
        (空で走る距離の合計 km, 使う台数, 違反の並び)。
    """
    problems, empty, carried = [], 0, Counter(found.outside or {})
    trucks = 0
    for loop, n in found.loops:
        km = 0
        for k, after in zip(loop.order, [*loop.order[1:], loop.order[0]], strict=True):
            v = data.loads[k]
            gap = data.km[v.b][data.loads[after].a]
            km += data.km[v.a][v.b] + gap
            empty += gap * n
            carried[k] += n
        if not within(data, km, len(loop.order)):
            problems.append(f"{'、'.join(data.name(k) for k in loop.order)}は1日で回れない")
        trucks += n
    if any(carried[k] != v.count for k, v in enumerate(data.loads)):
        problems.append("運ぶ便の過不足がある")
    if trucks > data.trucks:
        problems.append(f"車が{trucks - data.trucks}台足りない")
    return empty, trucks, problems


def by_hand(data):
    """今のやり方。荷主ごとに別の車を頼み、同じ区間を、積んで行って空で戻る。

    Returns
    -------
    tuple
        (空で走る距離の合計 km, 使う台数)。1日で往復できない便があれば (None, None)。
    """
    empty = trucks = 0
    for v in data.loads:
        if not v.count:
            continue
        trip, times_a_day = data.km[v.a][v.b] + data.km[v.b][v.a], 0
        while times_a_day < v.count and within(data, trip * (times_a_day + 1), times_a_day + 1):
            times_a_day += 1
        if not times_a_day:
            return None, None
        empty += data.km[v.b][v.a] * v.count
        trucks += math.ceil(v.count / times_a_day)
    return empty, trucks
