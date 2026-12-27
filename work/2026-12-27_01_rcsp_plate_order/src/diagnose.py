"""手配できない条件の原因を分類し、必要な緩和量を求める。"""

from collections import defaultdict
from dataclasses import dataclass
from graphlib import TopologicalSorter


@dataclass(frozen=True)
class Diagnosis:
    """実行可能性の判定結果。

    緩和量は、もう一方の上限を変えない場合の最小値。その上限だけを
    緩めても手配できないときは None。
    """

    status: str
    extra_h: int | None
    extra_qa_min: int | None


def frontier(quotes):
    """費用を無視し、両立できる完了時刻と担当時間の限界を求める。

    Parameters
    ----------
    quotes : list of Quote
        非巡回の手配候補。

    Returns
    -------
    list of tuple of (int, int)
        完了時刻（時間）の昇順に並べた、互いに支配されない
        （完了時刻、担当時間の分数）の組。終点に届かなければ空。

    Notes
    -----
    開始時刻は準備時刻の非減少関数なので、同じ点に早く、少ない担当時間で
    着いた候補があれば、もう一方を捨てても限界は変わらない。
    """
    graph = TopologicalSorter()
    outgoing = defaultdict(list)
    for edge in quotes:
        graph.add(edge.to_state, edge.from_state)
        outgoing[edge.from_state].append(edge)

    reached = defaultdict(set)
    reached["S"].add((0, 0))
    for state in graph.static_order():
        kept = []
        for time, qa in sorted(reached.pop(state, ())):
            if not kept or qa < kept[-1][1]:
                kept.append((time, qa))
        if state == "T":
            return kept
        for time, qa in kept:
            for edge in outgoing[state]:
                wait = (-time) % edge.interval_h if edge.interval_h else 0
                reached[edge.to_state].add(
                    (time + wait + edge.elapsed_h, qa + edge.qa_min)
                )
    return []


def diagnose(quotes, deadline_h=64, qa_limit=240):
    """条件が手配可能かを判定し、不能なら原因と緩和量を返す。

    Parameters
    ----------
    quotes : list of Quote
        手配候補。
    deadline_h : int
        引渡し期限（時間）。
    qa_limit : int
        品質担当の上限（分）。

    Returns
    -------
    Diagnosis
        status は「手配可能」「接続なし」「期限不足」「担当枠不足」
        「両方不足」「組合せ不可」のいずれか。「組合せ不可」は、片方の
        上限だけなら守れるが、同時には守れない状態。
    """
    points = frontier(quotes)
    if not points:
        return Diagnosis("接続なし", None, None)
    if any(time <= deadline_h and qa <= qa_limit for time, qa in points):
        return Diagnosis("手配可能", 0, 0)
    late = min(time for time, _ in points) > deadline_h
    over = min(qa for _, qa in points) > qa_limit
    status = {
        (True, True): "両方不足",
        (True, False): "期限不足",
        (False, True): "担当枠不足",
        (False, False): "組合せ不可",
    }[late, over]
    time = min((time for time, qa in points if qa <= qa_limit), default=None)
    qa = min((qa for time, qa in points if time <= deadline_h), default=None)
    return Diagnosis(
        status,
        None if time is None else time - deadline_h,
        None if qa is None else qa - qa_limit,
    )
