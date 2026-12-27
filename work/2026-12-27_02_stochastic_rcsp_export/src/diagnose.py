"""条件を満たす手配がないときの原因と、必要な緩和量を求める。"""

from dataclasses import dataclass, replace

from .solver import search


@dataclass(frozen=True)
class Diagnosis:
    """実行可能性の判定結果。緩和量は、ほかの条件を変えない場合の最小値。

    best_on_time は、納期と排出量の上限を変えずに達成できる遵守確率の最大値。
    その条件だけを緩めても手配できないときの緩和量は None。
    """

    status: str
    best_on_time: float
    extra_days: int | None
    extra_co2_kg: int | None


def _plans(services, start_day, due_day, co2_limit, target):
    """費用を無視して、排出量と遵守確率で支配されない手配を求める。"""
    free = [replace(s, cost_yen=0) for s in services]
    return search(free, start_day, due_day, co2_limit, target)


def diagnose(
    services, start_day=0, due_day=35, co2_limit=8000, target=0.95, longest=90
):
    """手配できるかを判定し、できなければ原因と緩和量を返す。

    Parameters
    ----------
    services : list of Service
        所要日数の分布が付いたサービス。
    start_day : int
        出荷できる日。
    due_day : int
        納期の日。
    co2_limit : float
        排出量の上限（kg）。
    target : float
        必要な納期遵守確率。
    longest : int
        納期の延長を調べる最大日数。これで足りなければ None とする。

    Returns
    -------
    Diagnosis
        status は「手配可能」「接続なし」「納期不足」「排出枠不足」
        「両方不足」「組合せ不可」のいずれか。「納期不足」は排出量の上限を
        外しても、「排出枠不足」は納期を外しても手配できない状態を表す。
    """
    unlimited = float("inf")
    far = max(start_day, due_day) + longest
    if not _plans(services, start_day, far, unlimited, 0):
        return Diagnosis("接続なし", 0.0, None, None)
    within = _plans(services, start_day, due_day, co2_limit, 0)
    best = max((p.on_time for p in within), default=0.0)
    if _plans(services, start_day, due_day, co2_limit, target):
        return Diagnosis("手配可能", best, 0, 0)

    any_co2 = _plans(services, start_day, due_day, unlimited, target)
    any_day = _plans(services, start_day, far, co2_limit, target)
    status = {
        (False, False): "両方不足",
        (False, True): "納期不足",
        (True, False): "排出枠不足",
        (True, True): "組合せ不可",
    }[bool(any_co2), bool(any_day)]

    extra_days = None
    if any_day:
        low, high = due_day, far
        while high - low > 1:
            middle = (low + high) // 2
            if _plans(services, start_day, middle, co2_limit, target):
                high = middle
            else:
                low = middle
        extra_days = high - due_day
    extra_co2 = min((p.co2_kg for p in any_co2), default=None)
    return Diagnosis(
        status, best, extra_days, None if extra_co2 is None else extra_co2 - co2_limit
    )
