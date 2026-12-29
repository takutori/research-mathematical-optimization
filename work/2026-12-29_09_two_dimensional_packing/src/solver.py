"""荷物を重ならないように荷台へ置き、使う奥行きを最小にする。入口は solve。

向き（軸）の数を2にすれば床への配置、3にすれば箱を積み重ねる配置になる。式は同じで、
「左・右」「前・後」に「下・上」が加わるだけである。
"""

import csv
import json
from dataclasses import dataclass
from itertools import product
from math import prod
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
WIDTH, DEPTH, HEIGHT = 0, 1, 2


@dataclass(frozen=True)
class Box:
    """荷物。size は (幅 w_i, 奥行き h_i) か (幅, 奥行き, 高さ)（cm、整数）。

    turn は、上から見て90度回してよいか。
    """

    name: str
    size: tuple
    turn: bool = True

    def shape(self, turned):
        """置いたときの大きさ。回したら、幅と奥行きが入れ替わる。"""
        return (self.size[1], self.size[0], *self.size[2:]) if turned else self.size


@dataclass(frozen=True)
class Data:
    """入力データ。

    bed は荷台の (幅 W, 奥行き H) か (幅, 奥行き, 高さ)（cm）、gap は荷物の間に空ける隙間 s（cm）。
    """

    boxes: tuple
    bed: tuple
    gap: int = 0


@dataclass(frozen=True)
class Place:
    """荷物の置き場所。at は左・前（・下）の角の座標（cm）、size は置いたときの大きさ。"""

    box: int
    at: tuple
    size: tuple
    turned: bool


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。places は置き場所、length は使う奥行き L（cm）、
    bound はその下界、left は置かない荷物の番号、seconds は時間（秒）、nodes は節点の数。
    """

    status: str
    places: tuple = ()
    length: int | None = None
    bound: float | None = None
    left: tuple = ()
    seconds: float = 0.0
    nodes: int = 0


def check(data):
    """入力の範囲を確かめる。

    Raises
    ------
    ValueError
        荷物がない、名前の重複、正でない大きさ、向きの数の不一致があるとき。
    """
    if not data.boxes:
        raise ValueError("荷物がありません")
    if len({b.name for b in data.boxes}) != len(data.boxes):
        raise ValueError("荷物の名前が重複しています")
    if len(data.bed) not in (2, 3) or any(len(b.size) != len(data.bed) for b in data.boxes):
        raise ValueError("荷台と荷物の、向きの数（2か3）をそろえてください")
    numbers = [*data.bed, *(n for b in data.boxes for n in b.size)]
    if min(numbers) <= 0 or data.gap < 0 or any(int(n) != n for n in [*numbers, data.gap]):
        raise ValueError("大きさは正の整数、隙間は0以上の整数にしてください（cm）")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        cargo.csv と settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """
    with (folder / "cargo.csv").open(encoding="utf-8-sig", newline="") as f:
        boxes = tuple(
            Box(r["name"], (int(r["width_cm"]), int(r["depth_cm"])), r["turn"] == "1")
            for r in csv.DictReader(f)
        )
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    data = Data(boxes, (s["bed_width_cm"], s["bed_depth_cm"]), s["gap_cm"])
    check(data)
    return data


def read_stack(folder=ROOT):
    """3次元の小さな例（stack.json）を読む。"""
    s = json.loads((folder / "stack.json").read_text(encoding="utf-8"))
    boxes = tuple(Box(b["name"], tuple(b["size_cm"]), b["turn"]) for b in s["boxes"])
    data = Data(boxes, tuple(s["bed_cm"]), s["gap_cm"])
    check(data)
    return data


def shapes(data, i):
    """荷物の向きのうち、奥行き以外の幅（と高さ）に収まるものを (回すか, 大きさ) で返す。"""
    box = data.boxes[i]
    turns = (False, True) if box.turn and box.size[0] != box.size[1] else (False,)
    sizes = [(t, box.shape(t)) for t in turns]
    axes = [k for k in range(len(data.bed)) if k != DEPTH]
    return [(t, size) for t, size in sizes if all(size[k] <= data.bed[k] for k in axes)]


def area_bound(data):
    """面積（体積）の合計から決まる、使う奥行きの下界（cm）。

    隙間 s は、荷台と荷物をどの向きにも s だけ大きくしたのと同じ。高さには隙間を取らない。
    """
    gaps = [0 if k == HEIGHT else data.gap for k in range(len(data.bed))]
    need = sum(prod(n + g for n, g in zip(b.size, gaps, strict=True)) for b in data.boxes)
    face = prod(data.bed[k] + gaps[k] for k in range(len(data.bed)) if k != DEPTH)
    return -(-need // face) - data.gap


def apart(data, a, b):
    """2つの置き場所が、どれかの向きで隙間を空けて離れているか。"""
    for k in range(len(data.bed)):
        gap = 0 if k == HEIGHT else data.gap
        if a.at[k] + a.size[k] + gap <= b.at[k] or b.at[k] + b.size[k] + gap <= a.at[k]:
            return True
    return False


def put_in_order(data, order):
    """荷物を order の順に1つずつ、一番手前（奥行きの終わりが一番小さい所）へ置く。

    候補は、荷台の角か、置いた荷物の端にそろえた位置。同じなら、前、下、左の順に選ぶ。

    Returns
    -------
    tuple of Place or None
        置き場所。幅か高さに収まらない荷物があれば None。
    """
    placed = []
    for i in order:
        options = []
        for turned, size in shapes(data, i):
            stops = []
            for k in range(len(data.bed)):
                gap = 0 if k == HEIGHT else data.gap
                stops.append(sorted({0, *(p.at[k] + p.size[k] + gap for p in placed)}))
            for at in product(*stops):
                if any(at[k] + size[k] > data.bed[k] for k in range(len(data.bed)) if k != DEPTH):
                    continue
                spot = Place(i, at, size, turned)
                if all(apart(data, spot, p) for p in placed):
                    key = (at[DEPTH] + size[DEPTH], at[DEPTH], at[2:], at[WIDTH], turned)
                    options.append((key, spot))
        if not options:
            return None
        placed.append(min(options, key=lambda item: item[0])[1])
    return tuple(placed)


def length_of(places):
    """使う奥行き（cm）。"""
    return max((p.at[DEPTH] + p.size[DEPTH] for p in places), default=0)


def by_hand(data):
    """今のやり方。床面積の大きい荷物から順に、一番手前へ置く。"""
    order = sorted(range(len(data.boxes)), key=lambda i: -prod(data.boxes[i].size[:2]))
    return put_in_order(data, order)


def first_plan(data):
    """並べる順を何通りか試し、一番短い置き方を返す。最適化の出発点と、上界に使う。"""
    keys = (
        lambda i: -prod(data.boxes[i].size),
        lambda i: -max(data.boxes[i].size[:2]),
        lambda i: -data.boxes[i].size[WIDTH],
        lambda i: -data.boxes[i].size[DEPTH],
    )
    size = range(len(data.boxes))
    plans = [by_hand(data), *(put_in_order(data, sorted(size, key=key)) for key in keys)]
    plans = [p for p in plans if p]
    return min(plans, key=length_of) if plans else None


def pull(data, shape, before):
    """決まった前後関係のもとで、どの荷物も左・前・下へ寄せる（最長路）。

    大きさが整数なので、座標も必ず整数になる。
    """
    at = {i: [0] * len(data.bed) for i in shape}
    for k in range(len(data.bed)):
        gap = 0 if k == HEIGHT else data.gap
        for _ in shape:
            for i, j in before[k]:
                at[j][k] = max(at[j][k], at[i][k] + shape[i][1][k] + gap)
    return tuple(Place(i, tuple(at[i]), size, turned) for i, (turned, size) in shape.items())


def solve(data, leave=False, limit_s=60, strong=True, big_m=1, settle=False):
    """使う奥行きが最小の置き方を求める。

    Parameters
    ----------
    data : Data
        入力。
    leave : bool
        False なら、全部を置くのに要る奥行きを最小にする（荷台の奥行き H は見ない）。
        True なら、H の中に置ける荷物の数を最大にし、置いた荷物の奥行きを短くする。
    limit_s : float
        制限時間（秒）。
    strong : bool
        True なら、面積の下界、並べられない組、対称性の式を加える。答えは変わらない。
    big_m : int
        Big M を、必要な最小の値の何倍にするか（比較用）。
    settle : bool
        True なら、奥行きを最小にした後、荷物の下の面の高さの合計を最小にする（3次元用）。

    Returns
    -------
    Result
        置き方。
    """
    check(data)
    n, axes = len(data.boxes), range(len(data.bed))
    options = [shapes(data, i) for i in range(n)]
    start = first_plan(data) if all(options) else None
    if start is None and not leave:
        return Result("実行不能")
    gaps = [0 if k == HEIGHT else data.gap for k in axes]
    # 隙間の分だけ荷台と荷物を大きくすると、隙間のない問題になる。
    top = [data.bed[k] + gaps[k] for k in axes]
    if not leave:
        top[DEPTH] = length_of(start) + data.gap
    pairs = [(i, j) for i in range(n) for j in range(n) if i != j]
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.TimeLimit, m.Params.MIPGap, m.Params.MIPGapAbs = limit_s, 0, 0.99
        m.Params.Threads, m.Params.Seed = 4, 1
        at = m.addVars(n, axes, ub=GRB.INFINITY)
        turn = m.addVars(n, vtype=GRB.BINARY)
        put = m.addVars(n, lb=0 if leave else 1, ub=1, vtype=GRB.BINARY)
        before = m.addVars(axes, pairs, vtype=GRB.BINARY)
        length = m.addVar(lb=0, ub=top[DEPTH])
        size, over = {}, {}
        for i, box in enumerate(data.boxes):
            allowed = [t for t, _ in options[i]]
            if not allowed:
                m.addConstr(put[i] == 0)
            if True not in allowed:
                m.addConstr(turn[i] == 0)
            elif False not in allowed:
                m.addConstr(turn[i] == 1)
            for k in axes:
                a, b = box.shape(False)[k] + gaps[k], box.shape(True)[k] + gaps[k]
                size[i, k] = a + (b - a) * turn[i]
                end = length if k == DEPTH else top[k]
                # 置かない荷物は大きさを見ない。荷台より大きい荷物があっても式が破れないようにする。
                over[i, k] = max(a - top[k], b - top[k], 0) if leave else 0
                m.addConstr(at[i, k] + size[i, k] <= end + over[i, k] * (1 - put[i]))
                if leave:
                    m.addConstr(at[i, k] <= top[k])
        for k in axes:
            for i, j in pairs:
                m.addConstr(
                    at[i, k] + size[i, k]
                    <= at[j, k] + big_m * top[k] * (1 - before[k, i, j]) + over[i, k] * (1 - put[i])
                )
        for i in range(n):
            for j in range(i + 1, n):
                ways = gp.quicksum(before[k, i, j] + before[k, j, i] for k in axes)
                m.addConstr(ways >= put[i] + put[j] - 1)
        if strong:
            space = [prod(box.size[k] + gaps[k] for k in axes) for box in data.boxes]
            face = prod(top[k] for k in axes if k != DEPTH)
            m.addConstr(gp.quicksum(space[i] * put[i] for i in range(n)) <= face * length)
            for i, j in pairs:
                for k in axes:
                    if k == DEPTH or i > j:
                        continue
                    # どの向きにしても横（上下）に並ばない組は、その関係を禁止する。
                    least = [min((s[k] for _, s in options[h]), default=0) for h in (i, j)]
                    if sum(least) + 2 * gaps[k] > top[k]:
                        m.addConstr(before[k, i, j] + before[k, j, i] == 0)
                same = data.boxes[i].size == data.boxes[j].size
                if i < j and same and data.boxes[i].turn == data.boxes[j].turn:
                    # 同じ大きさの荷物は、番号の順に前から置く。
                    m.addConstr(at[i, DEPTH] <= at[j, DEPTH])
                    m.addConstr(put[i] >= put[j])
            if not leave:
                # 左右、前後をひっくり返した置き方のうち、片方だけを残す。
                big = max(range(n), key=lambda i: space[i])
                alike = [b.size for b in data.boxes].count(data.boxes[big].size)
                m.addConstr(2 * at[big, WIDTH] + size[big, WIDTH] <= top[WIDTH])
                if alike == 1:
                    m.addConstr(2 * at[big, DEPTH] + size[big, DEPTH] <= length)
        if not leave:
            for p in start:
                turn[p.box].Start = p.turned
        m.setObjective(-put.sum() if leave else length)
        m.optimize()
        seconds, nodes = m.Runtime, int(m.NodeCount)
        if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", seconds=seconds, nodes=nodes)
        proved, bound = m.Status == GRB.OPTIMAL, m.ObjBound

        def current():
            shape = {}
            for i in range(n):
                if put[i].X > 0.5:
                    turned = turn[i].X > 0.5
                    shape[i] = (turned, data.boxes[i].shape(turned))
            chain = [
                [(i, j) for i, j in pairs if before[k, i, j].X > 0.5 and i in shape and j in shape]
                for k in axes
            ]
            return pull(data, shape, chain)

        places = current() if m.SolCount else start
        if places is None:
            return Result("未確定", seconds=seconds, nodes=nodes)
        if not leave and length_of(start) < length_of(places):
            places = start
        if settle and proved and not leave and len(data.bed) == 3:
            m.addConstr(length <= length_of(places) + data.gap)
            m.setObjective(gp.quicksum(at[i, HEIGHT] for i in range(n)))
            m.optimize()
            seconds, nodes = seconds + m.Runtime, nodes + int(m.NodeCount)
            if m.SolCount:
                places = current()
    left = tuple(i for i in range(n) if i not in {p.box for p in places})
    if leave:
        status = "最適" if proved else "未確定"
        kept = only(data, places)
        # 置く荷物が決まったら、その荷物だけで奥行きを短くし直す。
        short = solve(kept, limit_s=limit_s, strong=strong)
        if short.places and short.length <= length_of(places):
            numbers = sorted(p.box for p in places)
            places = tuple(Place(numbers[p.box], p.at, p.size, p.turned) for p in short.places)
        return Result(status, places, length_of(places), None, left, seconds + short.seconds, nodes)
    bound = max(bound - data.gap, 0)
    if proved:
        bound = length_of(places)
    return Result(
        "最適" if proved else "未確定", places, length_of(places), bound, left, seconds, nodes
    )


def only(data, places):
    """置いた荷物だけの入力を作る。"""
    chosen = sorted(p.box for p in places)
    return Data(tuple(data.boxes[i] for i in chosen), data.bed, data.gap)


def audit(data, places, left=(), depth=None):
    """置き方が要望を守っているかを、求解のモデルを使わずに調べる。

    Parameters
    ----------
    data : Data
        入力。
    places : sequence of Place
        置き場所。
    left : iterable of int
        置かないと報告された荷物。
    depth : int, optional
        守る奥行き（cm）。None なら調べない。

    Returns
    -------
    list of str
        違反。なければ空。
    """
    problems, names = [], [b.name for b in data.boxes]
    for p in places:
        box = data.boxes[p.box]
        if p.size != box.shape(p.turned) or (p.turned and not box.turn):
            problems.append(f"{names[p.box]}の向きか大きさが違う")
        limits = [depth if k == DEPTH else data.bed[k] for k in range(len(data.bed))]
        for k, limit in enumerate(limits):
            if p.at[k] < 0 or (limit is not None and p.at[k] + p.size[k] > limit):
                problems.append(f"{names[p.box]}が荷台からはみ出す")
    for number, p in enumerate(places):
        for q in places[number + 1 :]:
            if not apart(data, p, q):
                problems.append(f"{names[p.box]}と{names[q.box]}が重なるか、隙間が足りない")
    if sorted([*(p.box for p in places), *left]) != list(range(len(data.boxes))):
        problems.append("置き忘れか、二重に置いた荷物がある")
    return problems


def support(places):
    """3次元の置き方で、荷物の下の面のうち、床か下の荷物に触れている割合を求める。

    Returns
    -------
    dict of int to float
        荷物の番号から割合（0から1）への対応。
    """
    share = {}
    for p in places:
        if p.at[HEIGHT] == 0:
            share[p.box] = 1.0
            continue
        touching = 0
        for q in places:
            if q.at[HEIGHT] + q.size[HEIGHT] == p.at[HEIGHT]:
                sides = [
                    min(p.at[k] + p.size[k], q.at[k] + q.size[k]) - max(p.at[k], q.at[k])
                    for k in (WIDTH, DEPTH)
                ]
                touching += max(sides[0], 0) * max(sides[1], 0)
        share[p.box] = touching / (p.size[WIDTH] * p.size[DEPTH])
    return share
