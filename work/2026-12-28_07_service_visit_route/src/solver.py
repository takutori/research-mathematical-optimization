"""1日に、どの客先を、どの順で、何時に訪ねるかを決める。入口は solve。"""

import csv
import json
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("残業する", "約束を遅らせてもらう", "必須を別の日に回す")
DAY_END = 1440


@dataclass(frozen=True)
class Customer:
    """客先。

    x と y は地図の位置（km）、minutes は作業時間（分）、early と late は作業を始めてよい
    時刻の範囲（0時からの分）、points は優先度の点、must は必ず今日訪ねるかどうか。
    """

    name: str
    x: float
    y: float
    minutes: int
    early: int
    late: int
    points: int
    must: bool


@dataclass(frozen=True)
class Data:
    """入力データ。

    customers は客先の並び。travel[i][j] は移動時間（分）で、0番が営業所、
    k番（k は1以上）が customers[k-1]。時刻は0時からの分。
    """

    office: tuple
    customers: tuple
    travel: tuple
    start: int
    end: int
    lunch_from: int
    lunch_to: int
    lunch_minutes: int

    def name(self, i):
        """点の番号から名前を得る。"""
        return self.customers[i - 1].name if i else "営業所"

    def work(self, i):
        """点での作業時間（分）。営業所は0。"""
        return self.customers[i - 1].minutes if i else 0


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。order は訪ねる点の番号の並び、lunch は昼休みを取る点。
    points は点の合計、travel は移動時間の合計（分）、bound は点の合計の上界、
    amount は緩めた量、seconds は求解の時間（秒）。
    """

    status: str
    order: tuple = ()
    lunch: int | None = None
    points: int | None = None
    travel: int | None = None
    bound: float | None = None
    amount: float | None = None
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
        名前の重複、負の時間、逆転した時間帯、表の大きさの不一致などがあるとき。
    """
    size = len(data.customers) + 1
    if size < 2:
        raise ValueError("客先がありません")
    if len({c.name for c in data.customers}) != size - 1:
        raise ValueError("客先の名前が重複しています")
    if len(data.travel) != size or any(len(row) != size for row in data.travel):
        raise ValueError("移動時間の表の大きさが、客先の数と合いません")
    if any(data.travel[i][j] <= 0 for i in range(size) for j in range(size) if i != j):
        raise ValueError("移動時間は正の数にしてください")
    for c in data.customers:
        if c.minutes < 0 or c.points < 0 or c.early > c.late:
            raise ValueError(f"{c.name}：作業時間、点、時間帯を確かめてください")
    if data.start >= data.end or data.lunch_from > data.lunch_to or data.lunch_minutes < 0:
        raise ValueError("勤務時間か昼休みの時間帯が逆になっています")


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
                int(r["minutes"]),
                minute_of(r["early"]),
                minute_of(r["late"]),
                int(r["points"]),
                r["must"] == "1",
            )
            for r in csv.DictReader(f)
        )
    with (folder / "travel.csv").open(encoding="utf-8-sig", newline="") as f:
        table = {r["from"]: r for r in csv.DictReader(f)}
    names = ["営業所", *(c.name for c in customers)]
    try:
        travel = tuple(tuple(int(table[a][b]) for b in names) for a in names)
    except KeyError as error:
        raise ValueError(f"移動時間の表に {error} がありません") from error
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    times = (minute_of(s[k]) for k in ("start", "end", "lunch_from", "lunch_to"))
    data = Data(tuple(s["office_km"]), customers, travel, *times, s["lunch_minutes"])
    check(data)
    return data


def fastest(travel):
    """寄り道も含めて、最も早い移動時間の表を作る（Floyd–Warshall 法）。

    表の値が、必ず直接行くのが最も早いとは限らない。「間に合わない」と言い切るときに使う。
    """
    size, best = range(len(travel)), [list(row) for row in travel]
    for k in size:
        for i in size:
            for j in size:
                best[i][j] = min(best[i][j], best[i][k] + best[k][j])
    return best


def solve(data, relax=None, limit_s=30, continuous=False, strong=True):
    """点の合計が最大で、その中で移動時間が最短の回り方を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        RELAX のどれか。指定すると、点の代わりに、その条件を緩める量を最小にする。
    limit_s : float
        求解の制限時間（秒）。
    continuous : bool
        True なら、整数の条件を外した点の合計（上界）だけを求める。
    strong : bool
        True なら、足しても答えの変わらない強い式を加える。

    Returns
    -------
    Result
        回り方。緩めたときは amount に最小の量が入る。
    """
    check(data)
    n, c = len(data.customers) + 1, data.travel
    late_ok = relax == "約束を遅らせてもらう"
    last = DAY_END if relax == "残業する" else data.end
    early = [data.start, *(max(v.early, data.start) for v in data.customers)]
    late = [
        data.end,
        *(data.end if late_ok else min(v.late, last) for v in data.customers),
    ]
    s, rest = [data.work(i) for i in range(n)], data.lunch_minutes
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.TimeLimit, m.Params.MIPGap, m.Params.MIPGapAbs = limit_s, 0, 0.5
        m.Params.Threads, m.Params.Seed = 4, 1
        kind = GRB.CONTINUOUS if continuous else GRB.BINARY
        # 時間に間に合わない組は、枝がないものとして変数を作らない。
        arcs = [
            (i, j)
            for i in range(n)
            for j in range(n)
            if i != j and early[i] + s[i] + c[i][j] <= (late[j] if j else last)
        ]
        x = m.addVars(arcs, ub=1, vtype=kind)
        y = m.addVars(n, ub=1, vtype=kind)
        z = m.addVars(n, ub=1, vtype=kind)
        t = m.addVars(n, lb=early, ub=[max(a, b) for a, b in zip(early, late, strict=True)])
        noon = m.addVar(lb=data.lunch_from, ub=data.lunch_to)
        over = m.addVar(ub=last - data.end)
        slack = m.addVars(n, ub=DAY_END if late_ok else 0)
        m.addConstr(y[0] == 1)
        m.addConstrs(x.sum(i, "*") == y[i] for i in range(n))
        m.addConstrs(x.sum("*", i) == y[i] for i in range(n))
        for i, v in enumerate(data.customers, 1):
            if v.must and relax != "必須を別の日に回す":
                m.addConstr(y[i] == 1)
            if late[i] < early[i]:
                m.addConstr(y[i] == 0)
            if late_ok:
                m.addConstr(t[i] <= v.late + slack[i])
        m.addConstr(z.sum() == 1)
        m.addConstrs(z[i] <= y[i] for i in range(n))
        for i in range(n):
            m.addConstr(noon >= t[i] + s[i] - max(late[i] + s[i] - data.lunch_from, 0) * (1 - z[i]))
        for i, j in arcs:
            free = max(late[i] + s[i] + c[i][j] + rest - (early[j] if j else data.end), 0)
            wait = max(data.lunch_to + rest + c[i][j] - (early[j] if j else data.end), 0)
            arrive = t[j] if j else data.end + over
            m.addConstr(t[i] + s[i] + rest * z[i] + c[i][j] - free * (1 - x[i, j]) <= arrive)
            m.addConstr(noon + rest + c[i][j] - wait * (2 - x[i, j] - z[i]) <= arrive)
        points = gp.quicksum(v.points * y[i] for i, v in enumerate(data.customers, 1))
        travel = gp.quicksum(c[i][j] * x[i, j] for i, j in arcs)
        # 移動時間は勤務時間を超えないので、点の1点は、どんな移動の差よりも重い。
        weight = data.end - data.start + 1
        if strong:
            near = fastest(c)
            work = gp.quicksum(s[i] * y[i] for i in range(1, n))
            m.addConstr(travel + work + rest <= data.end + over - data.start)
            pairs = [(i, j) for i in range(1, n) for j in range(i + 1, n)]
            m.addConstrs(x.sum(i, j) + x.sum(j, i) <= y[k] for i, j in pairs for k in (i, j))
            m.addConstrs(
                y[i] + y[j] <= 1
                for i, j in pairs
                if early[i] + s[i] + near[i][j] > late[j] and early[j] + s[j] + near[j][i] > late[i]
            )
            for j in range(1, n):
                m.addConstr(
                    t[j]
                    >= early[j]
                    + gp.quicksum(
                        max(early[i] + s[i] + c[i][j] - early[j], 0) * x[i, j]
                        for i in range(n)
                        if (i, j) in x
                    )
                )
        amount = {
            None: None,
            "残業する": over,
            "約束を遅らせてもらう": slack.sum(),
            "必須を別の日に回す": gp.quicksum(
                1 - y[i] for i, v in enumerate(data.customers, 1) if v.must
            ),
        }[relax]
        if amount is None:
            m.setObjective(weight * points - travel, GRB.MAXIMIZE)
        else:
            m.setObjective(amount, GRB.MINIMIZE)
        m.optimize()
        seconds = m.Runtime
        if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", seconds=seconds)
        if continuous:
            return Result("最適", bound=points.getValue(), seconds=seconds)
        if not m.SolCount:
            return Result("未確定", seconds=seconds)
        step = {i: j for i, j in arcs if x[i, j].X > 0.5}
        order, here = [], step[0]
        while here:
            order.append(here)
            here = step[here]
        return Result(
            "最適" if m.Status == GRB.OPTIMAL else "未確定",
            tuple(order),
            next(i for i in range(n) if z[i].X > 0.5),
            sum(data.customers[i - 1].points for i in order),
            sum(c[i][j] for i, j in step.items()),
            m.ObjBound / weight if amount is None else None,
            None if amount is None else round(m.ObjVal, 3),
            seconds,
        )


def timeline(data, order, lunch):
    """決めた順と昼休みの場所で、できるだけ早く回ったときの時刻を計算し、違反を調べる。

    求解のモデルは使わない。

    Parameters
    ----------
    data : Data
        入力。
    order : sequence of int
        訪ねる点の番号。
    lunch : int
        昼休みを取る点の番号。作業が終わってから取る。

    Returns
    -------
    tuple
        (行の並び, 営業所に戻る時刻, 違反の並び)。行は (種類, 点, 始まり, 終わり) で、
        種類は 移動・待ち・作業・昼休み。
    """
    rows, problems, now, here = [], [], data.start, 0

    def rest():
        nonlocal now
        begin = max(now, data.lunch_from)
        if begin > now:
            rows.append(("待ち", here, now, begin))
        if begin > data.lunch_to:
            problems.append(f"昼休みが{clock(begin)}からになる")
        rows.append(("昼休み", here, begin, begin + data.lunch_minutes))
        now = begin + data.lunch_minutes

    if lunch == 0:
        rest()
    for i in order:
        v = data.customers[i - 1]
        rows.append(("移動", i, now, now + data.travel[here][i]))
        now, here = now + data.travel[here][i], i
        if now < v.early:
            rows.append(("待ち", i, now, v.early))
            now = v.early
        if now > v.late:
            problems.append(f"{v.name}に{now - v.late}分遅れる")
        rows.append(("作業", i, now, now + v.minutes))
        now += v.minutes
        if lunch == i:
            rest()
    rows.append(("移動", 0, now, now + data.travel[here][0]))
    now += data.travel[here][0]
    if now > data.end:
        problems.append(f"営業所に戻るのが{now - data.end}分遅れる")
    missing = [v.name for i, v in enumerate(data.customers, 1) if v.must and i not in order]
    problems += [f"必須の{name}を訪ねない" for name in missing]
    if len(set(order)) != len(order):
        problems.append("同じ客先を2回訪ねる")
    return rows, now, problems


def lunch_place(data, order):
    """違反がなく、最も早く戻れる昼休みの場所を選ぶ。なければ None。"""
    found = [(timeline(data, order, p), p) for p in (0, *order)]
    found = [(back, p) for (_, back, bad), p in found if not [b for b in bad if "必須" not in b]]
    return min(found)[1] if found else None


def distance(data, order):
    """営業所から出て戻るまでの移動時間の合計（分）。"""
    path = [0, *order, 0]
    return sum(data.travel[a][b] for a, b in pairwise(path))


def by_hand(data):
    """今のやり方。必須、点の高い順に1件ずつ、移動が最も増えない所へ入れていく。

    Returns
    -------
    tuple
        (訪ねる順, 昼休みの場所)。必須が入らなければ (None, None)。
    """
    order = []
    names = sorted(
        range(1, len(data.customers) + 1),
        key=lambda i: (
            not data.customers[i - 1].must,
            -data.customers[i - 1].points,
            i,
        ),
    )
    for i in names:
        trials = [order[:k] + [i] + order[k:] for k in range(len(order) + 1)]
        trials = [o for o in trials if lunch_place(data, o) is not None]
        if trials:
            order = min(trials, key=lambda o: distance(data, o))
        elif data.customers[i - 1].must:
            return None, None
    return (tuple(order), lunch_place(data, order)) if order else (None, None)
