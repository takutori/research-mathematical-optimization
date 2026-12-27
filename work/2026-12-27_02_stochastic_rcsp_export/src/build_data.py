"""架空の輸送サービスと所要日数の実績を作る。"""

import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261227
RECORDS = 100

# 遅れ日数ごとの確率。演習用の仮定で、実在のサービスの成績ではない。
SURE = {0: 1.0}
STEADY = {0: 0.85, 1: 0.15}
NORMAL = {0: 0.65, 1: 0.2, 2: 0.1, 3: 0.05}
OCEAN = {0: 0.55, 1: 0.2, 2: 0.12, 3: 0.07, 4: 0.04, 5: 0.02}
FAST_SHIP = {0: 0.75, 1: 0.15, 2: 0.07, 3: 0.03}
TRANSSHIP = {0: 0.35, 1: 0.2, 2: 0.15, 3: 0.1, 5: 0.08, 7: 0.07, 10: 0.05}
CUSTOMS = {0: 0.6, 1: 0.18, 2: 0.1, 4: 0.07, 6: 0.05}
RAIL = {0: 0.5, 1: 0.2, 2: 0.15, 3: 0.1, 5: 0.05}


def services():
    """輸送と作業のサービスを、最短日数と遅れの分布つきで並べる。

    Returns
    -------
    list of tuple
        出発状態、到着状態、内容、費用（万円）、CO2（kg）、運行間隔（日）、
        最初の出発日、最短日数、遅れの分布。
    """
    rows = []
    for k, (near, fee) in enumerate([(2, 0), (4, -2), (6, 3)], 1):
        site = f"K{k}"
        rows += [
            ("S", f"{site}_in", "定期集荷", near, 100, 1, 0, 1, NORMAL),
            ("S", f"{site}_in", "専用集荷", near + 5, 200, 0, 0, 1, SURE),
            (f"{site}_in", site, "通常梱包", 14 + fee, 50, 0, 0, 3, NORMAL),
            (f"{site}_in", site, "優先梱包", 21 + fee, 50, 0, 0, 2, STEADY),
        ]
        for p, far in enumerate([(3, 5, 9, 4), (1, 4, 8, 3), (5, 3, 4, 6)][k - 1], 1):
            port = f"P{p}"
            rows += [
                (site, f"{port}_in", "定期トラック", far, 100, 1, 0, 1, NORMAL),
                (site, f"{port}_in", "専用トラック", far + 6, 200, 0, 0, 1, SURE),
            ]
    for p in range(1, 5):
        rows += [
            (f"P{p}_in", f"P{p}", "通常の輸出手続き", 3, 0, 0, 0, 2, NORMAL),
            (f"P{p}_in", f"P{p}", "優先の輸出手続き", 7, 0, 0, 0, 1, STEADY),
        ]
    rows += [
        ("P1", "G1_in", "直行船", 45, 1000, 7, 3, 13, OCEAN),
        ("P1", "G1_in", "高速船", 78, 1500, 7, 5, 10, FAST_SHIP),
        ("P1", "G2_in", "直行船", 58, 1900, 7, 1, 25, OCEAN),
        ("P2", "G1_in", "積替え船", 30, 1200, 7, 2, 18, TRANSSHIP),
        ("P2", "G2_in", "積替え船", 42, 2100, 7, 4, 29, TRANSSHIP),
        ("P3", "G1_in", "直行船", 47, 1000, 7, 0, 12, OCEAN),
        ("P3", "G1_in", "積替え船", 33, 1200, 7, 4, 17, TRANSSHIP),
        ("P3", "G1_in", "高速船", 82, 1500, 7, 2, 9, FAST_SHIP),
        ("P3", "G2_in", "直行船", 60, 1900, 7, 6, 24, OCEAN),
        ("P4", "G3_in", "航空混載", 190, 42000, 2, 0, 4, NORMAL),
        ("P4", "G3_in", "航空直行", 260, 45000, 1, 0, 2, STEADY),
    ]
    for g in range(1, 4):
        rows += [
            (f"G{g}_in", f"G{g}", "通常の輸入手続き", 4, 0, 0, 0, 2, CUSTOMS),
            (f"G{g}_in", f"G{g}", "事前申告と優先検査", 11, 0, 0, 0, 1, STEADY),
        ]
    rows += [
        ("G1", "T", "鉄道", 28, 700, 2, 0, 7, RAIL),
        ("G1", "T", "トラック", 62, 3500, 0, 0, 4, NORMAL),
        ("G1", "T", "交代運転トラック", 86, 3600, 0, 0, 3, STEADY),
        ("G2", "T", "鉄道", 18, 300, 2, 1, 4, RAIL),
        ("G2", "T", "トラック", 34, 1300, 0, 0, 2, NORMAL),
        ("G3", "T", "トラック", 12, 300, 0, 0, 1, STEADY),
    ]
    return rows


def build(records=RECORDS, seed=SEED):
    """サービス表と、分布から乱数で作った実績を返す。

    Parameters
    ----------
    records : int
        サービス一つ当たりの実績件数。
    seed : int
        乱数の種。

    Returns
    -------
    tuple of (list of dict, list of dict)
        services.csv と records.csv の行。
    """
    rng = random.Random(seed)
    table, history = [], []
    for n, row in enumerate(services(), 1):
        origin, target, name, cost, co2, interval, first, days, late = row
        code = f"L{n:03}"
        table.append(
            {
                "id": code,
                "from_state": origin,
                "to_state": target,
                "operation": name,
                "cost_yen": cost * 10000,
                "co2_kg": co2,
                "interval_day": interval,
                "first_day": first,
            }
        )
        for number, extra in enumerate(
            rng.choices(list(late), list(late.values()), k=records), 1
        ):
            history.append({"service_id": code, "number": number, "days": days + extra})
    return table, history


def true_distributions():
    """実績を作った元の分布を返す。検証だけに使い、求解には渡さない。

    Returns
    -------
    dict of str to dict of int to float
        サービス ID ごとの、所要日数の確率。
    """
    return {
        f"L{n:03}": {row[7] + extra: p for extra, p in row[8].items()}
        for n, row in enumerate(services(), 1)
    }


if __name__ == "__main__":
    for name, rows in zip(("services", "records"), build(), strict=True):
        with (ROOT / f"{name}.csv").open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
