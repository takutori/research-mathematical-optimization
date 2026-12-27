"""現行ルール。荷物ごとに一番安い経路を選び、区間ごとに便数を切り上げる。"""

import heapq


def cheapest_path(data, commodity):
    """満載の便で割った運賃と積み替え費用で、一番安い経路を求める。

    Parameters
    ----------
    data : Data
        入力。
    commodity : tuple of str
        工場と倉庫。

    Returns
    -------
    list of tuple
        通る区間の並び。行ける経路がなければ空。
    """
    plant, warehouse = commodity
    heap, done = [(0, plant, [])], set()
    while heap:
        cost, i, path = heapq.heappop(heap)
        if i == warehouse:
            return path
        if i in done:
            continue
        done.add(i)
        for a in data.usable(commodity):
            if a[0] == i and a[1] not in done:
                step = data.lanes[a] / data.size + (data.handling if i in data.arrivals else 0)
                heapq.heappush(heap, (cost + step, a[1], [*path, a]))
    return []


def current_rule(data):
    """現行ルールで便数と荷物の流れを決める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of (dict, dict)
        区間から便数への対応と、(荷物, 区間) から枚数への対応。

    Notes
    -----
    便の上限と着車の上限は見ない。超えた分は audit の違反に、経路のない荷物は missing に表れる。
    """
    flow, load = {}, {}
    for k, b in data.demand.items():
        for a in cheapest_path(data, k) if b else []:
            flow[k, a] = b
            load[a] = load.get(a, 0) + b
    return {a: -(-v // data.size) for a, v in load.items()}, flow
