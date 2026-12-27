"""最安案の検算用に、手配を一件ずつ伸ばして調べる分枝限定法。"""

from collections import defaultdict
from functools import cache
from math import inf


def solve_branch_bound(quotes, deadline_h=64, qa_limit=240):
    """同じ状態の候補をまとめずに調べ、最小費用を求める。

    Parameters
    ----------
    quotes : list of Quote
        非巡回の手配候補。
    deadline_h : int
        引渡し期限（時間）。
    qa_limit : int
        品質担当の上限（分）。

    Returns
    -------
    int or None
        最小費用（円）。手配できなければ None。

    Notes
    -----
    残りの費用・時間・担当時間の下界を別々に求め、期限や担当枠を必ず
    超える候補と、見つかった最小費用以上になる候補だけを打ち切る。
    時間の下界は便待ちを0とみなすので、実際の残り時間を超えない。
    """
    outgoing = defaultdict(list)
    for quote in quotes:
        outgoing[quote.from_state].append(quote)

    @cache
    def bound(state, field):
        if state == "T":
            return 0
        return min(
            (
                getattr(q, field) + bound(q.to_state, field)
                for q in outgoing.get(state, ())
            ),
            default=inf,
        )

    def remaining(quote):
        return quote.cost_yen + bound(quote.to_state, "cost_yen")

    branches = {
        state: sorted(items, key=remaining) for state, items in outgoing.items()
    }
    best = inf
    stack = [("S", 0, 0, 0)]
    while stack:
        state, time, qa, cost = stack.pop()
        if (
            cost + bound(state, "cost_yen") >= best
            or time + bound(state, "elapsed_h") > deadline_h
            or qa + bound(state, "qa_min") > qa_limit
        ):
            continue
        if state == "T":
            best = cost
            continue
        for quote in reversed(branches[state]):
            gap = quote.interval_h
            start = -(-time // gap) * gap if gap else time
            stack.append(
                (
                    quote.to_state,
                    start + quote.elapsed_h,
                    qa + quote.qa_min,
                    cost + quote.cost_yen,
                )
            )
    return None if best == inf else best
