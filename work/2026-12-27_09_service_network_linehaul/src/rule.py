"""現行ルール。6割以上積める行き先だけ直行し、残りは決まった中継拠点を通す。"""

FULL = 0.6


def current_rule(data):
    """現行ルールで行き先表と台数を決める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of (dict, dict)
        (今いる拠点, 着地) から次の拠点への対応と、区間から台数への対応。

    Notes
    -----
    1. その拠点から出る荷物だけで1台の6割以上になる着地へは、直行する。
    2. それ以外は、自分の中継拠点へ送る。中継拠点は、着地の中継拠点へ送り、そこから着地へ送る。
    3. 区間ごとに台数を切り上げ、行きと帰りを、多い方の台数にそろえる。

    台数と積み替えの能力の上限は見ない。超えた分は、audit の違反として表れる。
    """
    table = {}
    for i in data.nodes:
        for d in data.nodes:
            if i == d:
                continue
            boxes = data.demand.get((i, d), 0)
            if (i, d) in data.lanes and boxes >= FULL * data.size:
                table[i, d] = d
            elif data.hub[i] != i:
                table[i, d] = data.hub[i]
            else:
                table[i, d] = d if data.hub[d] == i else data.hub[d]
    load = dict.fromkeys(data.lanes, 0)
    for (o, d), boxes in data.demand.items():
        i, steps = o, 0
        while i != d and steps < len(data.nodes):
            j = table[i, d]
            if (i, j) not in data.lanes:
                break
            load[i, j] += boxes
            i, steps = j, steps + 1
    count = {a: -(-v // data.size) for a, v in load.items()}
    trucks = {(i, j): max(v, count.get((j, i), 0)) for (i, j), v in count.items()}
    return table, {a: v for a, v in trucks.items() if v}
