"""現行ルール。荷物を上から順に、空いている一番安い経路へ載せ、後から動かさない。"""

import heapq

from .solver import audit


def cheapest_path(data, room, origin, destination, size):
    """枠が空いている区間だけを使う、最も安い経路を求める。

    Parameters
    ----------
    data : Data
        入力。
    room : dict
        区間ごとの空き枠。
    origin, destination : str
        出発と到着の駅。
    size : int
        1個が使う枠。

    Returns
    -------
    tuple of (float, list)
        1個の費用と、通る区間。経路がなければ費用は無限大。
    """
    queue, done = [(0, origin, [])], set()
    while queue:
        cost, i, path = heapq.heappop(queue)
        if i == destination:
            return cost, path
        if i in done:
            continue
        done.add(i)
        for a, (yen, _) in data.rail.items():
            if a[0] == i and a[1] not in done and room[a] >= size:
                heapq.heappush(queue, (cost + yen * size, a[1], [*path, a]))
    return float("inf"), []


def current_rule(data):
    """現行ルールで割り当てる。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of (dict, dict, dict)
        鉄道の個数、トラックの (個数, 台数)、品種ごとの届かない個数。

    Notes
    -----
    1個ずつ、空いている最も安い鉄道の経路に載せる。空きがないか、トラック1台を
    満載にした1個あたりの費用の方が安ければ、トラックに回す。
    """
    room = {a: slots for a, (_, slots) in data.rail.items()}
    rail, truck, left = {}, {}, data.trucks
    for k, (origin, destination, kind, boxes, yen) in data.shipments.items():
        size, count = data.slots[kind], 0
        for _ in range(boxes):
            cost, path = cheapest_path(data, room, origin, destination, size)
            if cost <= yen / data.per_truck[kind]:
                for a in path:
                    room[a] -= size
                    rail[k, a] = rail.get((k, a), 0) + 1
            else:
                count += 1
        trucks = min(left, -(-count // data.per_truck[kind]))
        if trucks:
            truck[k] = (min(count, trucks * data.per_truck[kind]), trucks)
            left -= trucks
    return rail, truck, audit(data, rail, truck)["missing"]
