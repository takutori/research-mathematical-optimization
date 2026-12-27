"""橋の補修計画を、多資源の制約付き最短路として Gurobi で解く。"""

import csv
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
MIN_END = 6


@dataclass(frozen=True)
class Bridge:
    """橋一つ。years_left は、補修しない場合に通行止めになるまでの年数。"""

    id: str
    length_m: int
    important: int
    years_left: int


@dataclass(frozen=True)
class Work:
    """橋ごとの工法。残り年数が min_left から max_left までの年に使える。"""

    bridge_id: str
    method: str
    min_left: int
    max_left: int
    gain_years: int
    cost_myen: int
    staff_days: int
    closure_days: int
    co2_t: int


@dataclass(frozen=True)
class Arc:
    """ある橋の1年分の選択。work が None なら補修しない。

    use は、資源の (種類, 年度) から使用量への対応。期間全体の資源は年度0。
    """

    tail: tuple
    head: tuple
    bridge_id: str
    year: int
    work: Work | None
    cost_myen: int
    use: tuple[tuple[tuple[str, int], int], ...]


@dataclass(frozen=True)
class Result:
    """求解の結果。費用と下界の単位は百万円、時間は秒。"""

    status: str
    cost_myen: int | None
    bound_myen: float | None
    seconds: float
    arcs: tuple[Arc, ...] = ()


@cache
def environment():
    """画面出力を止めた Gurobi の環境を作り、使い回す。

    Returns
    -------
    gurobipy.Env
        開始済みの環境。
    """
    return gp.Env(params={"OutputFlag": 0})


def _read(path, kind, texts):
    """CSV を読み、欠損と負の値を拒んで型を付ける。"""
    result = []
    with path.open(encoding="utf-8-sig", newline="") as source:
        for line, row in enumerate(csv.DictReader(source), 2):
            for key, value in row.items():
                if not (value or "").strip():
                    raise ValueError(f"{path.name}の{line}行目の{key}が欠けています")
                if key not in texts:
                    row[key] = int(value)
                    if row[key] < 0:
                        raise ValueError(f"{path.name}の{line}行目の{key}が負です")
            result.append(kind(**row))
    return result


def read_data(folder=ROOT):
    """橋、工法、資源の上限を読む。

    Parameters
    ----------
    folder : Path
        bridges.csv、works.csv、limits.csv のあるフォルダ。

    Returns
    -------
    tuple of (list of Bridge, list of Work, dict)
        limits は、資源の (種類, 年度) から上限への対応。

    Raises
    ------
    ValueError
        欠損、負の値、重複、存在しない橋への工法がある場合。
    """
    bridges = _read(folder / "bridges.csv", Bridge, {"id"})
    works = _read(folder / "works.csv", Work, {"bridge_id", "method"})
    rows = _read(folder / "limits.csv", dict, {"kind"})
    limits = {(row["kind"], row["year"]): row["limit"] for row in rows}
    ids = {b.id for b in bridges}
    if len(ids) < len(bridges) or len(limits) < len(rows):
        raise ValueError("橋または資源が重複しています")
    if unknown := {w.bridge_id for w in works} - ids:
        raise ValueError(f"橋の一覧にない工法があります: {sorted(unknown)}")
    return bridges, works, limits


def consumption(work, year):
    """ある年度に工法を使うときの、資源の使用量を並べる。

    Parameters
    ----------
    work : Work
        使う工法。
    year : int
        年度。

    Returns
    -------
    tuple of (tuple of (str, int), int)
        資源の (種類, 年度) と使用量の組。
    """
    return (
        (("予算", year), work.cost_myen),
        (("職員", year), work.staff_days),
        (("規制", 0), work.closure_days),
        (("CO2", 0), work.co2_t),
    )


def build_arcs(bridges, works, years=10, min_end=MIN_END):
    """橋を順につないだグラフの枝を作る。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    works : list of Work
        橋ごとの工法。
    years : int
        計画年数。
    min_end : int
        計画の終わりに必要な残り年数。

    Returns
    -------
    list of Arc
        始点 (0, 1, 残り年数) から終点 (橋の数, 1, 0) へ向かう枝。
        点は (橋の番号, 年度, 年度初めの残り年数)。途中で残り年数が
        1未満になる枝と、終点へ進めない枝は作らない。

    Notes
    -----
    最後の年度を終えた橋は、残り年数が min_end 以上なら次の橋の
    最初の点へ進む。
    """
    options = defaultdict(list)
    for work in works:
        options[work.bridge_id].append(work)
    result = []
    for b, bridge in enumerate(bridges):
        after = bridges[b + 1].years_left if b + 1 < len(bridges) else 0
        layers, layer = [], {bridge.years_left}
        for year in range(1, years + 1):
            arcs, following = [], set()
            for left in sorted(layer):
                for work in [None, *options[bridge.id]]:
                    if work and not work.min_left <= left <= work.max_left:
                        continue
                    new = left - 1 + (work.gain_years if work else 0)
                    if new < (min_end if year == years else 1):
                        continue
                    head = (b + 1, 1, after) if year == years else (b, year + 1, new)
                    arcs.append(
                        Arc(
                            (b, year, left),
                            head,
                            bridge.id,
                            year,
                            work,
                            work.cost_myen if work else 0,
                            consumption(work, year) if work else (),
                        )
                    )
                    following.add(new)
            layers.append(arcs)
            layer = following
        useful = {(b + 1, 1, after)}
        kept = []
        for arcs in reversed(layers):
            alive = [a for a in arcs if a.head in useful]
            useful = {a.tail for a in alive}
            kept[:0] = alive
        result += kept
    return result


def build_model(arcs, limits, relaxed=(), linear=False):
    """枝の選択を変数とする混合整数線形計画を作る。

    Parameters
    ----------
    arcs : list of Arc
        build_arcs の戻り値。
    limits : dict
        資源の (種類, 年度) から上限への対応。
    relaxed : iterable of tuple
        上限を超えてよい資源。超過量の合計を費用の代わりに最小化する。
    linear : bool
        True なら、変数を0以上1以下の実数に緩める。

    Returns
    -------
    tuple of (gurobipy.Model, list of gurobipy.Var, dict)
        モデル、枝の変数、資源ごとの制約。
    """
    model = gp.Model(env=environment())
    kind = GRB.CONTINUOUS if linear else GRB.BINARY
    x = list(model.addVars(len(arcs), ub=1, vtype=kind).values())
    flow, use = defaultdict(gp.LinExpr), defaultdict(gp.LinExpr)
    for var, arc in zip(x, arcs, strict=True):
        flow[arc.tail] += var
        flow[arc.head] -= var
        for resource, amount in arc.use:
            use[resource] += amount * var
    source, sink = min(flow), max(flow)
    for node, expression in flow.items():
        model.addConstr(expression == (node == source) - (node == sink), "flow")
    excess = {r: model.addVar() for r in relaxed}
    rows = {
        resource: model.addConstr(
            use[resource] - excess.get(resource, 0) <= limit,
            f"{resource[0]}_{resource[1]}",
        )
        for resource, limit in limits.items()
    }
    if excess:
        model.setObjective(gp.quicksum(excess.values()))
    else:
        model.setObjective(
            gp.quicksum(a.cost_myen * v for a, v in zip(arcs, x, strict=True))
        )
    return model, x, rows


def solve(bridges, works, limits, years=10, time_limit_s=30, gap=0):
    """資源の上限を守る最小費用の補修計画を求める。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    works : list of Work
        橋ごとの工法。
    limits : dict
        資源の (種類, 年度) から上限への対応。載せない資源は無制限。
    years : int
        計画年数。
    time_limit_s : float
        Gurobi の制限時間（秒）。
    gap : float
        許す相対ギャップ。1なら、費用が正の計画を一つ見つけた時点で止まる。

    Returns
    -------
    Result
        status は「最適」「実行不能」「打切り」。「打切り」では、見つかった
        中で最良の計画と、最適値の下界を返す。計画がなければ費用は None。
    """
    arcs = build_arcs(bridges, works, years)
    if len({a.bridge_id for a in arcs}) < len(bridges):
        return Result("実行不能", None, None, 0.0)
    model, x, _ = build_model(arcs, limits)
    model.Params.TimeLimit = time_limit_s
    model.Params.MIPGap = gap
    model.optimize()
    if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return Result("実行不能", None, None, model.Runtime)
    status = "最適" if model.Status == GRB.OPTIMAL else "打切り"
    if not model.SolCount:
        return Result(status, None, model.ObjBound, model.Runtime)
    chosen = tuple(a for a, v in zip(arcs, x, strict=True) if v.X > 0.5)
    return Result(status, round(model.ObjVal), model.ObjBound, model.Runtime, chosen)


def audit(bridges, chosen, limits, years=10, min_end=MIN_END):
    """計画を橋ごとに1年ずつたどり、費用・資源・状態を独立に検算する。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    chosen : iterable of tuple of (str, int, Work)
        橋の ID、年度、工法。
    limits : dict
        資源の上限。
    years : int
        計画年数。
    min_end : int
        計画の終わりに必要な残り年数。

    Returns
    -------
    dict
        cost_myen、資源の使用量 use、超過した資源 over、通行止めになった橋
        closed、計画終了時に残り年数が足りない橋 short。

    Raises
    ------
    ValueError
        残り年数の範囲外で工法を使う、または同じ年度に二度補修する場合。
    """
    plan, use = {}, defaultdict(int)
    cost = 0
    for bridge_id, year, work in chosen:
        if (bridge_id, year) in plan:
            raise ValueError(f"{bridge_id}を{year}年度に二度補修しています")
        plan[bridge_id, year] = work
        cost += work.cost_myen
        use["予算", year] += work.cost_myen
        use["職員", year] += work.staff_days
        use["規制", 0] += work.closure_days
        use["CO2", 0] += work.co2_t
    closed, short = [], []
    for bridge in bridges:
        left = bridge.years_left
        for year in range(1, years + 1):
            work = plan.get((bridge.id, year))
            if work and not work.min_left <= left <= work.max_left:
                raise ValueError(f"{bridge.id}の{year}年度に{work.method}は使えません")
            left += (work.gain_years if work else 0) - 1
            if left < 1:
                closed.append(bridge.id)
                break
        else:
            if left < min_end:
                short.append(bridge.id)
    over = {r: use[r] - v for r, v in limits.items() if use[r] > v}
    return {
        "cost_myen": cost,
        "use": dict(use),
        "over": over,
        "closed": closed,
        "short": short,
    }


def repairs(result):
    """求解結果から、補修する枝だけを (橋, 年度, 工法) で取り出す。

    Parameters
    ----------
    result : Result
        solve の戻り値。

    Returns
    -------
    list of tuple of (str, int, Work)
        年度、橋の順。
    """
    rows = [(a.bridge_id, a.year, a.work) for a in result.arcs if a.work]
    return sorted(rows, key=lambda row: (row[1], row[0]))
