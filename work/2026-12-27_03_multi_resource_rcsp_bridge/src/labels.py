"""資源の種類を増やしたときの状態の増え方を測るための動的計画法。"""

from collections import defaultdict
from time import perf_counter

import numpy as np


def solve_labels(arcs, limits, time_limit_s=10):
    """支配されない（費用、資源量）を点ごとに残し、最小費用を求める。

    Parameters
    ----------
    arcs : list of Arc
        solver.build_arcs の戻り値。橋と年度の順に並んでいる。
    limits : dict
        資源の (種類, 年度) から上限への対応。
    time_limit_s : float
        制限時間（秒）。超えたら途中で止める。

    Returns
    -------
    dict
        status（最適、実行不能、打切り）、cost_myen、seconds、残した状態の
        総数 labels、一つの点に残した状態の最大数 widest、処理した橋の数
        finished。

    Notes
    -----
    1行を（費用、資源量…）とする整数の表を点ごとに持つ。残りの経路で
    必ず使う量の下界を足して上限を超える状態は、先に捨てる。
    """
    began = perf_counter()
    names = list(limits)
    index = {name: k for k, name in enumerate(names)}
    caps = np.array([limits[n] for n in names], dtype=np.int64)
    outgoing = defaultdict(list)
    for arc in arcs:
        row = np.zeros(len(names) + 1, dtype=np.int64)
        row[0] = arc.cost_myen
        for name, amount in arc.use:
            if name in index:
                row[index[name] + 1] += amount
        outgoing[arc.tail].append((arc.head, row))
    source, sink = min(outgoing), max(a.head for a in arcs)

    least = {sink: np.zeros(len(names), dtype=np.int64)}
    for node in sorted(outgoing, reverse=True):
        least[node] = np.min([r[1:] + least[h] for h, r in outgoing[node]], axis=0)

    tables = defaultdict(list)
    tables[source].append(np.zeros((1, len(names) + 1), dtype=np.int64))
    total = widest = 0

    def report(status, cost, finished):
        return {
            "status": status,
            "cost_myen": cost,
            "seconds": perf_counter() - began,
            "labels": total,
            "widest": widest,
            "finished": finished,
        }

    for node in [*sorted(outgoing), sink]:
        if node not in tables:
            continue
        table = np.unique(np.concatenate(tables.pop(node)), axis=0)
        kept = np.empty_like(table)
        size = 0
        for number, row in enumerate(table):
            if number % 256 == 0 and perf_counter() - began > time_limit_s:
                widest = max(widest, size)
                total += size
                return report("打切り", None, node[0])
            if not size or not np.any(np.all(kept[:size] <= row, axis=1)):
                kept[size] = row
                size += 1
        kept = kept[:size].copy()
        total += size
        widest = max(widest, size)
        if node == sink:
            return report("最適", int(kept[:, 0].min()), node[0])
        for head, row in outgoing[node]:
            moved = kept + row
            moved = moved[np.all(moved[:, 1:] + least[head] <= caps, axis=1)]
            if len(moved):
                tables[head].append(moved)
    return report("実行不能", None, sink[0])
