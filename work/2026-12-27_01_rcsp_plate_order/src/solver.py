"""治具プレートの手配を非巡回グラフ上の資源制約付き最短路として解く。"""

import csv
from collections import defaultdict
from dataclasses import dataclass, replace
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT = [
    "R002",
    "R004",
    "R018",
    "R024",
    "R054",
    "R060",
    "R090",
    "R096",
    "R126",
    "R132",
    "R162",
    "R168",
    "R198",
]


@dataclass(frozen=True)
class Quote:
    """手配一件。運行間隔 0 は即時開始。"""

    id: str
    from_state: str
    to_state: str
    operation: str
    cost_yen: int
    elapsed_h: int
    qa_min: int
    interval_h: int


@dataclass(frozen=True)
class Plan:
    """同額最安の件数と代表経路。"""

    cost_yen: int
    ids: tuple[str, ...]
    count: int = 1


def read_quotes(path=ROOT / "quotes.csv"):
    """見積を読み込み、識別子と数値の前提を確認する。

    Parameters
    ----------
    path : Path
        見積 CSV のパス。

    Returns
    -------
    list of Quote
        原票順の見積。

    Raises
    ------
    ValueError
        欠損、重複 ID、整数以外の数値、負の値がある場合。
    """
    result = []
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        for line, row in enumerate(csv.DictReader(source), 2):
            if any(not (row.get(key) or "").strip() for key in Quote.__annotations__):
                raise ValueError(f"{line}行目に欠損があります")
            for key in ("cost_yen", "elapsed_h", "qa_min", "interval_h"):
                row[key] = int(row[key])
                if row[key] < 0:
                    raise ValueError(f"{line}行目の{key}が負です")
            quote = Quote(**row)
            if quote.id in seen:
                raise ValueError(f"重複した見積ID {quote.id}")
            seen.add(quote.id)
            result.append(quote)
    return result


def solve(quotes, deadline_h=64, qa_limit=240):
    """品質枠を守る手配の最安案と最早引渡し時間を求める。

    Parameters
    ----------
    quotes : list of Quote
        非巡回の手配候補。並列の枝も別の見積として扱う。
    deadline_h : int
        月曜09時からの期限（時間）。
    qa_limit : int
        品質担当者の上限（分）。

    Returns
    -------
    tuple of (Plan or None, int or None)
        期限内の最安案と、期限を外した最早経過時間。該当経路がなければ各々 None。

    Notes
    -----
    同一点で資源ベクトル（経過時間、品質担当分数）が同じなら、以後の
    選択肢と待ち時間も同じ。最安の接頭経路だけを残し、同額なら件数を足す。
    """
    graph = TopologicalSorter()
    outgoing = defaultdict(list)
    for edge in quotes:
        graph.add(edge.to_state, edge.from_state)
        outgoing[edge.from_state].append(edge)

    labels = defaultdict(dict)
    labels["S"][0, 0] = Plan(0, ())
    for state in graph.static_order():
        if state == "T":
            break
        for (time, qa), plan in labels.pop(state, {}).items():
            for edge in outgoing[state]:
                used = qa + edge.qa_min
                if used > qa_limit:
                    continue
                wait = (-time) % edge.interval_h if edge.interval_h else 0
                key = (time + wait + edge.elapsed_h, used)
                target = labels[edge.to_state]
                old = target.get(key)
                cost = plan.cost_yen + edge.cost_yen
                if old is None or cost < old.cost_yen:
                    target[key] = Plan(cost, plan.ids + (edge.id,), plan.count)
                elif cost == old.cost_yen:
                    target[key] = replace(old, count=old.count + plan.count)

    earliest = min((time for time, qa in labels["T"]), default=None)
    feasible = [plan for (time, qa), plan in labels["T"].items() if time <= deadline_h]
    if not feasible:
        return None, earliest
    best = min(feasible, key=lambda p: p.cost_yen)
    count = sum(p.count for p in feasible if p.cost_yen == best.cost_yen)
    return replace(best, count=count), earliest


def schedule(quotes, ids):
    """見積 ID 列から接続を確認し、出発時刻と費用を独立に集計する。

    Parameters
    ----------
    quotes : list of Quote
        元の見積。
    ids : sequence of str
        S から T までの手配順。

    Returns
    -------
    list of dict
        待ち時間、開始・完了の経過時間、費用、累積担当分数。

    Raises
    ------
    ValueError
        見積が存在しない、接続が不正、または終点に達しない場合。
    """
    by_id = {q.id: q for q in quotes}
    state = "S"
    time = qa = 0
    rows = []
    for code in ids:
        edge = by_id.get(code)
        if edge is None or edge.from_state != state:
            raise ValueError(f"{state} から {code} は選べません")
        interval = edge.interval_h
        start = ((time + interval - 1) // interval) * interval if interval else time
        end = start + edge.elapsed_h
        qa += edge.qa_min
        rows.append(
            {
                "id": code,
                "operation": edge.operation,
                "wait_h": start - time,
                "start_h": start,
                "end_h": end,
                "cost_yen": edge.cost_yen,
                "cumulative_qa_min": qa,
            }
        )
        time, state = end, edge.to_state
    if state != "T":
        raise ValueError("引渡しが未完了です")
    return rows
