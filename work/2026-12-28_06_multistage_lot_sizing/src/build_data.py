"""架空のスチール家具の工場の、入力ファイルを作る。"""

import csv
import json
import random

from .solver import ROOT

SEED = 20261228
DAYS = 10
# 品目, 工程, 1個の時間（分）, 段取りの時間（分）, 段取りの費用, 1個を1日持つ費用,
# 始めの在庫, 最後に残す在庫, 1箱の個数
ITEMS = [
    ("台車・小", "組立", 3.0, 30, 3000, 24, 40, 20, 5),
    ("台車・大", "組立", 3.5, 30, 3000, 32, 30, 20, 5),
    ("作業台", "組立", 4.0, 40, 4000, 40, 20, 10, 5),
    ("ラック", "組立", 5.0, 40, 4000, 48, 20, 10, 5),
    ("塗装天板・小", "塗装", 0.8, 45, 6000, 6, 180, 120, 20),
    ("塗装天板・大", "塗装", 1.0, 45, 6000, 9, 120, 80, 20),
    ("塗装脚", "塗装", 0.25, 45, 6000, 2, 480, 400, 40),
    ("天板・小", "プレス", 0.6, 60, 9000, 3, 160, 100, 20),
    ("天板・大", "プレス", 0.8, 60, 9000, 5, 100, 80, 20),
    ("脚", "プレス", 0.2, 60, 9000, 1, 480, 400, 40),
]
# 部品, 親, 親1個に使う個数
BOM = [
    ("塗装天板・小", "台車・小", 1),
    ("塗装天板・大", "台車・大", 1),
    ("塗装天板・大", "作業台", 1),
    ("塗装天板・小", "ラック", 3),
    ("塗装脚", "台車・小", 4),
    ("塗装脚", "台車・大", 4),
    ("塗装脚", "作業台", 4),
    ("塗装脚", "ラック", 4),
    ("天板・小", "塗装天板・小", 1),
    ("天板・大", "塗装天板・大", 1),
    ("脚", "塗装脚", 1),
]
# 製品の、1日の出荷の平均（個）。日ごとに、出荷のない日と多い日がある。
MEAN = {"台車・小": 30, "台車・大": 22, "作業台": 16, "ラック": 14}


def main():
    """入力ファイルを保存する。"""
    rng = random.Random(SEED)
    heads = [f"day{t + 1}" for t in range(DAYS)]
    demand = [
        (p, *(5 * round(mean * rng.choice((0, 0.5, 1, 1, 1.5, 2)) / 5) for _ in range(DAYS)))
        for p, mean in MEAN.items()
    ]
    # 塗装は、6日目の午後に設備の点検がある。
    capacity = [
        (k, *(240 if k == "塗装" and t == 5 else 480 for t in range(DAYS)))
        for k in ("組立", "塗装", "プレス")
    ]
    tables = {
        "items": (
            "item,stage,minutes,setup_minutes,setup_yen,holding_yen,start_pcs,finish_pcs,lot_pcs",
            ITEMS,
        ),
        "bom": ("part,parent,pcs", BOM),
        "demand": (",".join(["item", *heads]), demand),
        "capacity": (",".join(["stage", *heads]), capacity),
    }
    for name, (head, rows) in tables.items():
        with open(ROOT / f"{name}.csv", "w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(head.split(","))
            writer.writerows(rows)
    (ROOT / "settings.json").write_text(json.dumps({"days": DAYS}) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
