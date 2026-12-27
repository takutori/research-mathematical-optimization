"""現行ルール。各地域の製品を、運賃が一番安い工場から順に割り当てる。"""

from .solver import audit


def current_rule(data):
    """現行ルールで生産と配送の分担を決める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of (dict, dict)
        (地域, 工場, 製品) から量への対応と、届かない量。

    Notes
    -----
    1. 製品ごとに、各地域を、その製品を作れて運賃が最も安い工場に割り当てる。
       生産量が最低ロットに届かない工場があれば、量が最も少ない工場をやめて、割り当て直す。
    2. 作れる工場が少ない製品から（同じなら量の少ない順に）、工場の時間が許す分だけ作る。
       あふれた分は、すでにその製品を作っている工場に、運賃の安い順に回す。
       それでも残る分は届かない。
    """
    total = {k: sum(d for (_, q), d in data.demand.items() if q == k) for k in data.products}
    home, active = {}, {}
    for k in data.products:
        plants = [j for j, q in data.lines if q == k]
        while plants:
            near = {i: min(plants, key=lambda j: data.freight[j, i]) for i in data.regions}
            volume = {j: sum(data.demand[i, k] for i in near if near[i] == j) for j in plants}
            weak = [j for j in plants if volume[j] < data.lines[j, k][3]]
            if not weak or len(plants) == 1:
                break
            plants.remove(min(weak, key=volume.get))
        home |= {(i, k): j for i, j in near.items()} if plants else {}
        active[k] = [j for j in plants if volume[j]]
    room, ship = dict(data.capacity), {}
    for k in sorted(data.products, key=lambda k: (sum(q == k for _, q in data.lines), total[k])):
        opened = [j for j in active[k] if room[j] >= data.lines[j, k][1] + data.lines[j, k][0]]
        for j in opened:
            room[j] -= data.lines[j, k][1]
        left = {}
        for i in data.regions:
            order = [home[i, k]] if home[i, k] in opened else []
            left[i] = place(data, ship, room, i, k, data.demand[i, k], order)
        for i in data.regions:
            order = sorted(opened, key=lambda j: data.freight[j, i])
            place(data, ship, room, i, k, left[i], order)
        # 能力不足で最低ロットに届かなくなった工場では作らない。
        for j in opened:
            made = sum(v for (_, p, q), v in ship.items() if (p, q) == (j, k))
            if made < max(1, data.lines[j, k][3]):
                room[j] += data.lines[j, k][1] + data.lines[j, k][0] * made
                ship = {key: v for key, v in ship.items() if key[1:] != (j, k)}
    return ship, audit(data, ship)["missing"]


def place(data, ship, room, region, product, pallets, order):
    """工場を順に使い、時間の許す分だけ割り当てる。

    Parameters
    ----------
    data : Data
        入力。
    ship, room : dict
        割り当てと、工場の残り時間。上書きする。
    region, product : str
        地域と製品。
    pallets : int
        割り当てる量。
    order : list of str
        使う工場の順。

    Returns
    -------
    int
        割り当てられなかった量。
    """
    for j in order:
        amount = min(pallets, room[j] // data.lines[j, product][0])
        if amount:
            key = (region, j, product)
            ship[key] = ship.get(key, 0) + amount
            room[j] -= amount * data.lines[j, product][0]
            pallets -= amount
    return pallets
