"""演習用の入力データを作る。数値はすべて架空。"""

import csv
import json
from datetime import date, timedelta

from .solver import ROOT

WEEKS = 16
START = date(2027, 4, 5)
# 全国の1週間の需要（ロット）。4月から7月へ向けて増える。
TOTAL = [60, 62, 66, 70, 76, 84, 92, 100, 110, 120, 132, 145, 158, 168, 172, 165]
SHARE = {
    "北日本": 0.09,
    "関東": 0.34,
    "中部": 0.15,
    "関西": 0.18,
    "中国・四国": 0.10,
    "九州": 0.14,
}
# 大型連休で工場が止まる週の稼働率。
WORKING = {4: 0.8, 5: 0.4}
PLANTS = {"西工場": (60, 15, 24, 0, 300), "東工場": (45, 12, 18, 60, 380)}
LANES = [
    ("西工場", "関東倉庫", 150, 40, 0),
    ("西工場", "関西倉庫", 50, 45, 0),
    ("西工場", "九州倉庫", 190, 20, 1),
    ("東工場", "関東倉庫", 80, 45, 0),
    ("東工場", "関西倉庫", 110, 25, 0),
    ("東工場", "九州倉庫", 270, 10, 1),
    ("関東倉庫", "北日本", 170, 25, 0),
    ("関東倉庫", "関東", 50, 65, 0),
    ("関東倉庫", "中部", 110, 15, 0),
    ("関西倉庫", "中部", 90, 25, 0),
    ("関西倉庫", "関西", 45, 40, 0),
    ("関西倉庫", "中国・四国", 100, 20, 0),
    ("関西倉庫", "九州", 180, 10, 0),
    ("九州倉庫", "九州", 50, 25, 0),
    ("九州倉庫", "中国・四国", 110, 10, 0),
]
WAREHOUSES = [
    ("関東倉庫", 60, 12, 40, 30, 25, 0, 10, 15),
    ("関西倉庫", 45, 12, 30, 30, 20, 0, 8, 12),
    ("九州倉庫", 20, 12, 10, 30, 8, 8, 4, 5),
]


def write(name, header, rows):
    """表を CSV に保存する。

    Parameters
    ----------
    name : str
        ファイル名。
    header : list of str
        列名。
    rows : iterable
        行。
    """
    with open(ROOT / name, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def split(total):
    """全国の需要を、割合に応じて整数で地域に分ける。

    Parameters
    ----------
    total : int
        全国の需要。

    Returns
    -------
    dict of str to int
        地域ごとの需要。合計は total に等しい。
    """
    parts = {r: int(total * s) for r, s in SHARE.items()}
    order = sorted(SHARE, key=lambda r: parts[r] - total * SHARE[r])
    for region in order[: total - sum(parts.values())]:
        parts[region] += 1
    return parts


def main():
    """入力ファイルを作り直す。"""
    write(
        "production.csv",
        ["plant", "week", "regular_lots", "overtime_lots", "min_lots"],
        [
            (p, t, *(int(v * WORKING.get(t, 1)) for v in values[:3]))
            for p, values in PLANTS.items()
            for t in range(1, WEEKS + 1)
        ],
    )
    write(
        "lanes.csv",
        ["origin", "destination", "cost_kyen", "capacity_lots", "lead_weeks"],
        LANES,
    )
    write(
        "warehouses.csv",
        [
            "warehouse",
            "own_lots",
            "own_kyen",
            "outside_lots",
            "outside_kyen",
            "initial_lots",
            "arriving_lots",
            "safety_lots",
            "final_lots",
        ],
        WAREHOUSES,
    )
    write(
        "demand.csv",
        ["region", "week", "lots"],
        [
            (r, t, lots)
            for t, total in enumerate(TOTAL, 1)
            for r, lots in split(total).items()
        ],
    )
    settings = {
        "weeks": [str(START + timedelta(weeks=k)) for k in range(WEEKS)],
        "plants": {
            p: {"regular_kyen": v[3], "overtime_kyen": v[4]} for p, v in PLANTS.items()
        },
    }
    (ROOT / "settings.json").write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
