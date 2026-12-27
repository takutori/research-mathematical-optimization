"""比較に使う現行ルール。早い週から順に決め、決めた分は動かさない。"""

import heapq

from .solver import SINK, SOURCE, build_network


def cheapest_path(out, room, arcs, starts, goal):
    """残りのある枝だけで、出発点の集合から一番安い経路を探す。

    Parameters
    ----------
    out : dict
        点から、出る枝の番号への対応。
    room : list of int
        枝の残り。
    arcs : list of Arc
        枝。費用は0以上。
    starts : iterable
        出発できる点。
    goal : object
        届け先の点。

    Returns
    -------
    list of int or None
        枝の番号。届かなければ None。
    """
    best = dict.fromkeys(starts, 0)
    back, queue, number = {}, [], 0
    for node in best:
        heapq.heappush(queue, (0, number, node))
        number += 1
    done = set()
    while queue:
        cost, _, node = heapq.heappop(queue)
        if node in done:
            continue
        done.add(node)
        if node == goal:
            path = []
            while node in back:
                path.append(back[node])
                node = arcs[back[node]].tail
            return path[::-1]
        for e in out.get(node, ()):
            head = arcs[e].head
            if room[e] and cost + arcs[e].cost < best.get(head, float("inf")):
                best[head] = cost + arcs[e].cost
                back[head] = e
                heapq.heappush(queue, (best[head], number, head))
                number += 1
    return None


def current_rule(data):
    """早い週の必要量から順に、一番安い届け方を割り当てる。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of (tuple of int, dict)
        枝の流量と、届かなかった量（点ごと）。

    Notes
    -----
    下限の分を先に流し、残りの必要量を週の順に埋める。前に決めた流れを
    取り消さないので、残余ネットワークの逆向きの枝は使わない。
    """
    arcs, need = build_network(data)
    left = dict(need)
    for a in arcs:
        left[a.head] -= a.lower
        left[a.tail] += a.lower
    flow, room = [a.lower for a in arcs], [a.upper - a.lower for a in arcs]
    out = {}
    for e, a in enumerate(arcs):
        out.setdefault(a.tail, []).append(e)
    supply = {n: -v for n, v in left.items() if v < 0}
    goals = [n for n in need if left[n] > 0 and n not in (SOURCE, SINK)]
    missing = {}
    for goal in [*sorted(goals, key=lambda n: n[1]), SINK]:
        lots = left[goal]
        while lots > 0:
            path = cheapest_path(out, room, arcs, [n for n, v in supply.items() if v], goal)
            if path is None:
                missing[goal] = lots
                break
            start = arcs[path[0]].tail
            step = min(lots, supply[start], *(room[e] for e in path))
            for e in path:
                room[e] -= step
                flow[e] += step
            supply[start] -= step
            lots -= step
    missing.pop(SINK, None)
    return tuple(flow), missing
