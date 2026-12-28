"""営業所の間の荷物量を作る。基本条件の表と、検証で使う条件の両方に使う。"""

import csv
import random
from dataclasses import replace

from .solver import ROOT, Data, Office, read_offices

# 営業所の規模の目安。架空の会社の荷物量を作るための仮の値。
SIZE = {
    "仙台": 5,
    "新潟": 3,
    "東京": 16,
    "長野": 3,
    "静岡": 4,
    "名古屋": 9,
    "金沢": 3,
    "大阪": 12,
    "高松": 3,
    "広島": 4,
    "福岡": 7,
    "鹿児島": 2,
}


def flows(names, rng, scale=0.45):
    """営業所の規模の積に比例する荷物量を、乱数で揺らして作る。

    Parameters
    ----------
    names : iterable of str
        営業所。
    rng : random.Random
        乱数。
    scale : float
        量の大きさ。

    Returns
    -------
    dict
        (出発, 到着) から、1日のかご台車の数への対応。
    """
    names = list(names)
    return {
        (i, j): max(1, round(scale * SIZE[i] * SIZE[j] * rng.uniform(0.7, 1.3)))
        for i in names
        for j in names
        if i != j
    }


def change(data, rng):
    """荷物量、ハブの数、使えるハブの数、能力、割引を、乱数で変える。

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
    volume = rng.uniform(0.7, 1.3)
    amounts = {
        pair: max(1, round(n * volume * rng.uniform(0.6, 1.4))) for pair, n in data.flows.items()
    }
    offices = dict(data.offices)
    if rng.random() < 0.3:
        k = rng.choice(data.candidates())
        offices[k] = replace(offices[k], candidate=False)
    hubs = rng.randint(2, 5)
    trunk = rng.choice([6, 8, 10, 12, 14, 16])
    return replace(
        data,
        offices=offices,
        flows=amounts,
        hubs=hubs,
        links=rng.randint(1, min(3, hubs)),
        trunk=trunk,
    )


def region(rng, size, candidates, hubs, links, slack=None):
    """営業所の位置と荷物量を乱数で決めた条件を作る。規模の検証に使う。

    Parameters
    ----------
    rng : random.Random
        乱数。
    size, candidates, hubs, links : int
        営業所、ハブの候補、置くハブ、使えるハブの数。
    slack : float, optional
        置くハブの能力の合計が、荷物の合計の何倍か。指定しなければ、上限はないとみなせる。

    Returns
    -------
    Data
        作った条件。
    """
    weight = {f"N{n + 1:02}": rng.randint(2, 16) for n in range(size)}
    flow = {
        (i, j): max(1, round(0.3 * a * b * rng.uniform(0.7, 1.3)))
        for i, a in weight.items()
        for j, b in weight.items()
        if i != j
    }
    total = sum(flow.values())
    room = round(total * slack / hubs) if slack else total
    offices = {
        i: Office(rng.uniform(33, 38), rng.uniform(131, 141), n < candidates, room)
        for n, i in enumerate(weight)
    }
    return Data(offices, flow, hubs, links, 20, 10, 20)


def main():
    """基本条件の荷物量を flows.csv に保存する。"""
    table = flows(read_offices(ROOT), random.Random(20261228))
    with open(ROOT / "flows.csv", "w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["from", "to", "cages"])
        out.writerows([i, j, n] for (i, j), n in table.items())


if __name__ == "__main__":
    main()
