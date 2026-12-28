"""架空の需要の記録 demand.csv を作る。"""

import csv
import math
import random
from datetime import date, timedelta

from .solver import DAYS, ROOT

SEED = 20261228
WEEKS = 104
# 曜日ごとの需要の大きさ。週末の外食に向けて、金曜と土曜が多い。
SHAPE = (0.8, 0.7, 0.9, 1.0, 1.4, 1.2)


def demand_rows(rng):
    """忙しい時期と暇な時期が続く、日ごとの需要を作る。

    Parameters
    ----------
    rng : random.Random
        乱数。

    Returns
    -------
    list of dict
        1行が1営業日。日曜は休み。

    Notes
    -----
    需要は 40 × 曜日 × 時期 × その日のばらつき。時期の対数は、前の日の0.9倍に乱数を足して動かす。
    4%の日には、宴会などのまとまった注文で1.6倍になる。
    """
    rows, level = [], 0.0
    first = date(2024, 12, 30)
    for n in range(WEEKS * len(DAYS)):
        week, k = divmod(n, len(DAYS))
        level = 0.9 * level + rng.gauss(0, 0.11)
        value = 40 * SHAPE[k] * math.exp(level + rng.gauss(0, 0.16))
        if rng.random() < 0.04:
            value *= 1.6
        day = first + timedelta(days=7 * week + k)
        rows.append({"date": day.isoformat(), "weekday": DAYS[k], "demand_case": round(value)})
    return rows


def main():
    """需要の記録を保存する。"""
    rows = demand_rows(random.Random(SEED))
    with open(ROOT / "demand.csv", "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
