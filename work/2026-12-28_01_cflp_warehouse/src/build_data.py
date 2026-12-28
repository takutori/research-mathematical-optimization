"""検証に使う条件を、乱数で作る。"""

from dataclasses import replace

from .solver import Customer, Data, Site


def change(data, rng):
    """量、運賃、距離の上限、使える候補地を、乱数で変える。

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
    volume = rng.uniform(0.7, 1.4)
    customers = {
        i: replace(c, demand=max(1, round(c.demand * volume * rng.uniform(0.6, 1.4))))
        for i, c in data.customers.items()
    }
    sites = {j: replace(s, fixed=round(s.fixed * rng.uniform(0.7, 1.3))) for j, s in data.sites.items()}
    if rng.random() < 0.3:
        del sites[rng.choice(list(sites))]
    return Data(customers, sites, rng.choice([25, 30, 40, 50, 60]), rng.randint(130, 260))


def region(rng, customers, sites, slack):
    """得意先と候補地を、300 km四方ほどの地域に散らした条件を作る。規模の検証に使う。

    Parameters
    ----------
    rng : random.Random
        乱数。
    customers, sites : int
        得意先と候補地の数。
    slack : float
        候補地すべての能力の合計が、量の合計の何倍か。

    Returns
    -------
    Data
        距離の上限がない条件。
    """

    def place():
        return rng.uniform(35, 37.7), rng.uniform(138, 141.3)

    points = {
        f"C{n + 1:03}": Customer(*place(), rng.randint(20, 400)) for n in range(customers)
    }
    total = sum(c.demand for c in points.values())
    shares = [rng.uniform(0.7, 1.3) for _ in range(sites)]
    stores = {}
    for n, share in enumerate(shares):
        capacity = round(total * slack * share / sum(shares))
        fixed = round(capacity * rng.uniform(2500, 4000))
        stores[f"W{n + 1:02}"] = Site(*place(), fixed, capacity)
    return Data(points, stores, 40, 9999)
