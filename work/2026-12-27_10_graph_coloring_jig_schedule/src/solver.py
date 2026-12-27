"""注文を半日枠に割り当てる計画を、グラフ彩色問題として Gurobi で解く。

色が半日枠、点が注文、枝が「同時に作れない組」に当たる。枠の番号は1から始まる。
"""

import csv
import json
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from itertools import combinations, product
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("荒削り", "精密", "ふつう")
RELAX = ("残業の枠を増やす", "機械を増やす", "治具を増やす", "納期を遅らせる", "翌週に回す")


@dataclass(frozen=True)
class Data:
    """入力データ。

    orders は注文から (使う治具の組, 納期の枠, 加工の種類) への対応。納期がなければ None で、
    その週のどの枠でもよい。加工の種類は KINDS のどれか。jigs は治具から個数への対応。
    machines は同時に使える機械の台数、slots は通常の勤務で使える枠の数。
    """

    orders: dict
    jigs: dict
    machines: int
    slots: int

    def users(self, jig):
        """治具を使う注文を返す。"""
        return [i for i, (jigs, _, _) in self.orders.items() if jig in jigs]

    def of(self, kind):
        """加工の種類が kind の注文を返す。"""
        return [i for i, (_, _, k) in self.orders.items() if k == kind]

    def due(self, order):
        """注文を入れてよい最後の枠を返す。"""
        due = self.orders[order][1]
        return self.slots if due is None else min(due, self.slots)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。used は使う枠の数、bound はその下界。
    plan は注文から枠の番号、extra は緩めた場所から量への対応。
    """

    status: str
    used: float | None = None
    bound: float | None = None
    plan: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)
    seconds: float = 0.0


@cache
def environment():
    """画面出力を止めた Gurobi の環境を作り、使い回す。

    Returns
    -------
    gurobipy.Env
        開始済みの環境。
    """
    return gp.Env(params={"OutputFlag": 0, "Threads": 4})


def read_data(folder=ROOT):
    """入力ファイルを読む。

    Parameters
    ----------
    folder : pathlib.Path
        入力ファイルのあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。

    Raises
    ------
    ValueError
        入力に不備がある場合。
    """

    def table(name):
        with open(folder / name, encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    orders, jigs = table("orders.csv"), table("jigs.csv")
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        data = Data(
            orders={
                r["order"]: (
                    tuple(r["jigs"].split(";")) if r["jigs"] else (),
                    int(r["due_slot"]) if r["due_slot"] else None,
                    r["kind"],
                )
                for r in orders
            },
            jigs={r["jig"]: int(r["copies"]) for r in jigs},
            machines=settings["machines"],
            slots=settings["slots"],
        )
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ValueError(f"入力の項目が足りないか、整数でない値があります: {error}") from error
    if (len(orders), len(jigs)) != (len(data.orders), len(data.jigs)):
        raise ValueError("同じ注文か治具が重複しています")
    check(data)
    return data


def check(data):
    """入力の不備を調べる。

    Parameters
    ----------
    data : Data
        入力。

    Raises
    ------
    ValueError
        注文がない、知らない治具や加工の種類がある、数が範囲の外にある場合。
    """
    if not data.orders:
        raise ValueError("注文がありません")
    for name, (jigs, due, kind) in data.orders.items():
        if not set(jigs) <= set(data.jigs) or len(set(jigs)) != len(jigs):
            raise ValueError(f"{name}: 知らない治具か、重複した治具があります")
        if kind not in KINDS:
            raise ValueError(f"{name}: 知らない加工の種類です")
        if due is not None and due < 1:
            raise ValueError(f"{name}: 納期の枠は1以上にしてください")
    if min([*data.jigs.values(), 0]) < 0 or data.machines < 1 or data.slots < 1:
        raise ValueError("治具の個数は0以上、機械の台数と枠の数は1以上にしてください")


def conflicts(data):
    """同じ枠に入れられない注文の組を返す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    list of tuple
        個数が1の治具を共有する組と、荒削りと精密の組。重複は除く。
    """
    found = {}
    for jig, copies in data.jigs.items():
        if copies == 1:
            found |= dict.fromkeys(combinations(data.users(jig), 2))
    rank = {i: n for n, i in enumerate(data.orders)}
    mixed = product(data.of("荒削り"), data.of("精密"))
    found |= dict.fromkeys(tuple(sorted(p, key=rank.get)) for p in mixed)
    return list(found)


def first_fit(data, names):
    """注文を順に、納期を見ずに、入れられる一番早い枠へ入れる。

    Parameters
    ----------
    data : Data
        入力。個数が0の治具は、1個あるとみなす。
    names : iterable of str
        注文を入れる順。

    Returns
    -------
    dict
        注文から枠の番号への対応。枠の数の上限は見ない。
    """
    plan, slots = {}, []
    for i in names:
        jigs, _, kind = data.orders[i]
        for t in range(len(slots) + 1):
            if t == len(slots):
                slots.append([])
            use = Counter(j for k in slots[t] for j in data.orders[k][0])
            if (
                len(slots[t]) < data.machines
                and not {"荒削り", "精密"} <= {kind, *(data.orders[k][2] for k in slots[t])}
                and all(use[j] < max(1, data.jigs[j]) for j in jigs)
            ):
                break
        slots[t].append(i)
        plan[i] = t + 1
    return plan


def build_model(data, relax=None, linear=False, pairwise=False, ordered=True):
    """枠への割り当てを決めるモデルを作る。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。
    linear : bool
        True なら、整数の条件を外す。
    pairwise : bool
        True なら、同時に作れない条件を、注文2件ずつの条件に分けて書く。答えは変わらない。
    ordered : bool
        True なら、早い枠から使う条件を加える。使う枠の数は変わらない。

    Returns
    -------
    tuple
        モデル、変数の対応（x, y）、緩める量の対応。
    """
    model = gp.Model(env=environment())
    whole, binary = (GRB.CONTINUOUS,) * 2 if linear else (GRB.INTEGER, GRB.BINARY)
    horizon = data.slots
    if relax == RELAX[0]:
        # 納期のない注文だけが残業の枠を使える。その注文だけで並べた枠の数を超えて要ることはない。
        free = [i for i, (_, due, _) in data.orders.items() if due is None]
        horizon += max(first_fit(data, free).values(), default=0)
    slots = range(1, horizon + 1)
    last = {
        i: horizon if relax == RELAX[3] or due is None else data.due(i)
        for i, (_, due, _) in data.orders.items()
    }
    x = model.addVars(
        [(i, t) for i in data.orders for t in slots if t <= last[i]], vtype=binary, ub=1, name="x"
    )
    y = model.addVars(slots, vtype=binary, ub=1, name="y")
    # 枠を荒削り用にするなら1。精密用とふつうだけの枠なら0。
    h = model.addVars(slots, vtype=binary, ub=1, name="h")
    model.addConstrs(h[t] <= y[t] for t in slots)
    more, jigs, skip = 0, {}, {}
    if relax == RELAX[1]:
        more = model.addVar(vtype=whole, name="more")
    if relax == RELAX[2]:
        jigs = {j: model.addVar(vtype=whole, name="jigs") for j in data.jigs}
    if relax == RELAX[4]:
        skip = {i: model.addVar(vtype=binary, ub=1, name="skip") for i in data.orders}
    for i in data.orders:
        model.addConstr(x.sum(i, "*") + skip.get(i, 0) == 1)
    for (i, t), v in x.items():
        kind = data.orders[i][2] if not pairwise else "ふつう"
        room = {"荒削り": h[t], "精密": y[t] - h[t], "ふつう": y[t]}
        model.addConstr(v <= room[kind])
    single = [j for j, copies in data.jigs.items() if copies == 1] if pairwise else []
    edges = conflicts(data) if pairwise else []
    for t in slots:
        model.addConstr(x.sum("*", t) <= data.machines * y[t] + more)
        for j, copies in data.jigs.items():
            if j not in single:
                used = gp.quicksum(x[i, t] for i in data.users(j) if (i, t) in x)
                model.addConstr(used <= copies * y[t] + jigs.get(j, 0))
        for a, b in edges:
            if (a, t) in x and (b, t) in x:
                model.addConstr(x[a, t] + x[b, t] <= y[t])
        if ordered and t > 1:
            model.addConstr(y[t - 1] >= y[t])
    model.setObjective(y.sum())
    extra = jigs or skip
    if relax == RELAX[0]:
        extra = {slot_name(data, t): y[t] for t in slots if t > data.slots}
    if relax == RELAX[1]:
        extra = {"機械": more}
    if relax == RELAX[3]:
        extra = {
            i: gp.quicksum((t - data.due(i)) * x[i, t] for t in slots if t > data.due(i))
            for i, (_, due, _) in data.orders.items()
            if due is not None and due < data.slots
        }
    return model, (x, y), extra


def solve(data, relax=None, linear=False, time_limit_s=20, pairwise=False, ordered=True):
    """使う枠の数が最小の計画を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。緩める量を最小にし、その中で使う枠の数を最小にする。
    linear : bool
        True なら、整数の条件を外した下界を求める。
    time_limit_s : float
        1回の求解の制限時間（秒）。
    pairwise, ordered : bool
        build_model と同じ。

    Returns
    -------
    Result
        結果。

    Notes
    -----
    緩める量の最小化が時間内に終わらなければ「打切り」とし、見つかった中で最小の量を返す。
    """
    check(data)
    model, (x, y), extra = build_model(data, relax, linear, pairwise, ordered)
    model.Params.TimeLimit = time_limit_s
    model.Params.MIPGap = 0
    # 目的関数の値は整数なので、下界との差が1未満なら最適と分かる。
    model.Params.MIPGapAbs = 0.99
    seconds, proved = 0.0, True
    if relax:
        amount = gp.quicksum(extra.values())
        model.setObjective(amount)
        model.optimize()
        seconds += model.Runtime
        proved = model.Status == GRB.OPTIMAL
        if not model.SolCount:
            return Result(failure(model), seconds=seconds)
        model.addConstr(amount <= round(model.ObjVal))
        model.setObjective(y.sum())
    model.optimize()
    seconds += model.Runtime
    if not model.SolCount:
        return Result(failure(model), seconds=seconds)
    status = "最適" if proved and model.Status == GRB.OPTIMAL else "打切り"
    if linear:
        return Result(status, model.ObjVal, model.ObjVal, seconds=seconds)
    value = {k: v.X if isinstance(v, gp.Var) else v.getValue() for k, v in extra.items()}
    return Result(
        status,
        round(model.ObjVal),
        -int(-(model.ObjBound - 1e-6) // 1),
        {i: t for (i, t), v in x.items() if v.X > 0.5},
        {k: round(v) for k, v in value.items() if v > 0.5},
        seconds,
    )


def failure(model):
    """解がないときの状態を、実行不能と時間切れに分ける。"""
    return "実行不能" if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD) else "打切り"


def slot_name(data, t):
    """枠の番号を、曜日と午前・午後の名前にする。

    Parameters
    ----------
    data : Data
        入力。
    t : int
        枠の番号。

    Returns
    -------
    str
        「月午前」など。通常の勤務を超える枠は「残業1」など。
    """
    if t > data.slots:
        return f"残業{t - data.slots}"
    if data.slots > 10:
        return f"枠{t}"
    return "月火水木金"[(t - 1) // 2] + ("午前" if t % 2 else "午後")


def audit(data, plan):
    """計画が要望を守るかを、モデルを使わずに検算する。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        注文から枠の番号への対応。

    Returns
    -------
    dict
        使う枠の数 used と、違反を述べた文の並び problems。
    """
    problems = [f"{i}: 入っていない" for i in data.orders if i not in plan]
    for i, t in plan.items():
        if t < 1 or t > data.slots:
            problems.append(f"{i}: 使えない枠に入っている")
        elif t > data.due(i):
            problems.append(f"{i}: 納期に遅れる")
    for t in sorted(set(plan.values())):
        inside = [i for i, s in plan.items() if s == t]
        if len(inside) > data.machines:
            problems.append(f"枠{t}: 機械が足りない")
        use = Counter(j for i in inside for j in data.orders[i][0])
        problems += [f"枠{t}: {j}が足りない" for j, v in use.items() if v > data.jigs[j]]
        if {"荒削り", "精密"} <= {data.orders[i][2] for i in inside}:
            problems.append(f"枠{t}: 荒削りと精密が混ざっている")
    return {"used": len(set(plan.values())), "problems": problems}


if __name__ == "__main__":
    found = solve(read_data())
    print(found.status, found.used, "枠", found.plan)
