"""検証に使う条件を、乱数で作る。"""

from dataclasses import replace
from itertools import combinations

from .solver import Data, Machine, Zone


def change(data, rng):
    """基本条件から、製品の量・動かせる台数・床・使える区画・離す組を変える。

    Parameters
    ----------
    data : Data
        基本条件。
    rng : random.Random
        乱数。

    Returns
    -------
    Data
        変えた条件。
    """
    products = {
        p: (round(pallets * rng.uniform(0.4, 1.8)), route)
        for p, (pallets, route) in data.products.items()
    }
    zones = dict(data.zones)
    if rng.random() < 0.3:
        k = rng.choice([k for k, z in zones.items() if z.strong])
        zones[k] = replace(zones[k], strong=False)
    free = [it.zone for it in data.machines.values() if it.fixed]
    if rng.random() < 0.3:
        k = rng.choice([k for k in zones if k not in free])
        zones[k] = replace(zones[k], usable=False)
    apart = list(data.apart)
    if rng.random() < 0.4:
        pairs = [p for p in combinations(data.machines, 2) if p not in apart]
        apart.append(rng.choice(pairs))
    return Data(data.machines, zones, products, tuple(apart), rng.randint(1, 10))


def grid(rng, columns, rows, dense):
    """区画が全部埋まり、要望のない工場を作る。難しさの比較に使う。

    Parameters
    ----------
    rng : random.Random
        乱数。
    columns, rows : int
        区画の列と行の数。設備も同じ数にする。
    dense : bool
        True なら全部の設備の間に運搬がある。False なら6製品が、設備の6割を順に通る。

    Returns
    -------
    Data
        どの設備も自由に動かせる条件。
    """
    zones = {
        f"{'ABCDEF'[r]}{c + 1}": Zone(12 * c + 6, 10 * (rows - r) - 5, True)
        for r in range(rows)
        for c in range(columns)
    }
    names = [f"M{n + 1:02}" for n in range(columns * rows)]
    machines = {i: Machine(k) for i, k in zip(names, zones, strict=True)}
    if dense:
        products = {f"{a}{b}": (rng.randint(1, 20), (a, b)) for a, b in combinations(names, 2)}
    else:
        steps = max(2, round(0.6 * len(names)))
        products = {
            f"P{n + 1}": (rng.randint(4, 15), tuple(rng.sample(names, steps))) for n in range(6)
        }
    return Data(machines, zones, products, (), len(names))
