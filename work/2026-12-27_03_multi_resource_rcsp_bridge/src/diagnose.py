"""計画が立てられないときに、矛盾する上限と必要な緩和量を求める。"""

from dataclasses import dataclass, field

from gurobipy import GRB

from .solver import build_arcs, build_model

KINDS = ("予算", "職員", "規制", "CO2")


@dataclass(frozen=True)
class Diagnosis:
    """実行可能性の判定結果。

    alone は、ほかの種類の上限を外しても守れない種類。conflict は、
    同時には守れない上限の組で、どれか一つを外せば守れる。extra は、
    その種類の上限だけを緩める場合の、合計が最小になる超過量。
    緩めても計画できない種類は None。
    """

    status: str
    alone: tuple[str, ...] = ()
    conflict: tuple[tuple[str, int], ...] = ()
    extra: dict = field(default_factory=dict)


def _solved(model, time_limit_s):
    """モデルを解き、解があるかを返す。判定できなければ例外を出す。"""
    model.Params.TimeLimit = time_limit_s
    model.Params.MIPGap = 0
    model.optimize()
    if model.Status == GRB.OPTIMAL:
        return True
    if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return False
    raise TimeoutError("制限時間内に判定できませんでした")


def diagnose(bridges, works, limits, years=10, time_limit_s=30):
    """計画できるかを判定し、できなければ原因と緩和量を返す。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    works : list of Work
        橋ごとの工法。
    limits : dict
        資源の (種類, 年度) から上限への対応。
    years : int
        計画年数。
    time_limit_s : float
        一回の求解の制限時間（秒）。

    Returns
    -------
    Diagnosis
        status は「計画可能」「工法なし」「単独不足」「組合せ不可」。
        「工法なし」の conflict には、対象の橋の (ID, 0) を並べる。

    Raises
    ------
    TimeoutError
        制限時間内に判定できない場合。
    """
    arcs = build_arcs(bridges, works, years)
    ready = {a.bridge_id for a in arcs}
    if missing := tuple((b.id, 0) for b in bridges if b.id not in ready):
        return Diagnosis("工法なし", conflict=missing)
    model, _, rows = build_model(arcs, limits)
    if _solved(model, time_limit_s):
        return Diagnosis("計画可能", extra={kind: {} for kind in KINDS})

    resources = set(rows.values())
    for constraint in model.getConstrs():
        if constraint not in resources:
            constraint.IISConstrForce = 1
    model.computeIIS()
    conflict = tuple(name for name, row in rows.items() if row.IISConstr)

    alone, extra = [], {}
    for kind in KINDS:
        chosen = {r: v for r, v in limits.items() if r[0] == kind}
        if not chosen:
            continue
        if not _solved(build_model(arcs, chosen)[0], time_limit_s):
            alone.append(kind)
        relaxed, x, _ = build_model(arcs, limits, relaxed=chosen)
        extra[kind] = None
        if _solved(relaxed, time_limit_s):
            used = dict.fromkeys(chosen, 0)
            for var, arc in zip(x, arcs, strict=True):
                if var.X > 0.5:
                    for resource, amount in arc.use:
                        if resource in used:
                            used[resource] += amount
            extra[kind] = {r: used[r] - v for r, v in chosen.items() if used[r] > v}
    return Diagnosis(
        "単独不足" if alone else "組合せ不可", tuple(alone), conflict, extra
    )
