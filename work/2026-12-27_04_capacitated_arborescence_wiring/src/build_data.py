"""架空の組立ラインの機器配置を、乱数の種を固定して作る。"""

import csv
import random

from .solver import ROOT, Device

# 種類: (選ばれる割合, 電流の下限と上限（0.1A単位）, 渡り出力の数)
KINDS = {
    "入出力ユニット": (0.6, (15, 45), 2),
    "カメラ": (0.15, (8, 20), 0),
    "操作盤": (0.1, (5, 15), 0),
    "電動シリンダ": (0.15, (30, 60), 0),
}
WIDTH_M, DEPTH_M, AISLE_M = 36, 20, (9, 11)


def make_devices(count, seed):
    """通路をはさんだ両側に、重ならないように機器を置く。

    Parameters
    ----------
    count : int
        機器の数。
    seed : int
        乱数の種。

    Returns
    -------
    list of Device
        機器の一覧。
    """
    rng = random.Random(seed)
    rows = [y for y in range(1, DEPTH_M) if not AISLE_M[0] <= y <= AISLE_M[1]]
    places = rng.sample([(x, y) for x in range(3, WIDTH_M) for y in rows], count)
    names = list(KINDS)
    result = []
    for number, (x, y) in enumerate(sorted(places), 1):
        kind = rng.choices(names, [KINDS[n][0] for n in names])[0]
        _, (low, high), ports = KINDS[kind]
        amount = rng.randint(low, high) / 10
        result.append(Device(f"D{number:02}", kind, x, y, amount, ports))
    return result


if __name__ == "__main__":
    with (ROOT / "devices.csv").open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerow(Device.__dataclass_fields__)
        for d in make_devices(24, 20261227):
            writer.writerow(vars(d).values())
