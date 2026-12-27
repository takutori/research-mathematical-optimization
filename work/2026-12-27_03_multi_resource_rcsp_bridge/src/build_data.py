"""架空の市の橋、補修工法、年度ごとの上限を作る。"""

import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261227
YEARS = 10

# 工法、使える残り年数の範囲、延びる年数、標準の本格補修を1とした費用・
# 職員・規制日数・CO2 の倍率。
METHODS = [
    ("予防補修", 6, 15, 8, 0.30, 0.45, 0.35, 0.25),
    ("予防補修（夜間）", 6, 15, 8, 0.40, 0.55, 0.12, 0.28),
    ("本格補修", 1, 5, 20, 1.00, 1.00, 1.00, 1.00),
    ("本格補修（夜間）", 1, 5, 20, 1.30, 1.20, 0.35, 1.10),
    ("新工法", 1, 10, 20, 1.15, 0.60, 0.60, 0.50),
]


def build(count=20, seed=SEED):
    """橋と、橋ごとの工法の見積を作る。

    Parameters
    ----------
    count : int
        橋の数。
    seed : int
        乱数の種。

    Returns
    -------
    tuple of (list of dict, list of dict)
        bridges.csv と works.csv の行。
    """
    rng = random.Random(seed)
    bridges, works = [], []
    for n in range(1, count + 1):
        size = rng.randint(4, 24)
        important = rng.random() < 0.4
        code = f"B{n:02}"
        bridges.append(
            {
                "id": code,
                "length_m": size * 5,
                "important": int(important),
                "years_left": rng.choice([2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]),
            }
        )
        cost = 10 + size * 4 + rng.randint(-5, 5)
        staff = 30 + size * 3
        closure = (20 + size * 2) * (2 if important else 1)
        co2 = 10 + size * 5
        for name, low, high, gain, *rate in METHODS:
            amounts = zip((cost, staff, closure, co2), rate, strict=True)
            fee, work, close, gas = (max(1, round(a * r)) for a, r in amounts)
            works.append(
                {
                    "bridge_id": code,
                    "method": name,
                    "min_left": low,
                    "max_left": high,
                    "gain_years": gain,
                    "cost_myen": fee,
                    "staff_days": work,
                    "closure_days": close,
                    "co2_t": gas,
                }
            )
    return bridges, works


def limits(budget=120, staff=130, closure=700, co2=640, years=YEARS):
    """資源ごとの上限の表を作る。

    Parameters
    ----------
    budget : int
        年度ごとの予算（百万円）。
    staff : int
        年度ごとの職員の作業日数（人日）。
    closure : int
        期間全体の交通規制（日）。
    co2 : int
        期間全体の排出量（t）。
    years : int
        計画年数。

    Returns
    -------
    list of dict
        limits.csv の行。year が0の行は期間全体の上限。
    """
    rows = [
        {"kind": kind, "year": year, "limit": value}
        for kind, value in (("予算", budget), ("職員", staff))
        for year in range(1, years + 1)
    ]
    return [
        *rows,
        {"kind": "規制", "year": 0, "limit": closure},
        {"kind": "CO2", "year": 0, "limit": co2},
    ]


if __name__ == "__main__":
    for name, rows in zip(
        ("bridges", "works", "limits"), (*build(), limits()), strict=True
    ):
        with (ROOT / f"{name}.csv").open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
