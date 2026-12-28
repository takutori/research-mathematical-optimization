"""架空の品目の入力ファイルを作る。"""

import csv
import json

from .solver import ROOT

# 品目, 1週間に使う量（箱）, 1箱の床面積（m²、積み重ねたときの割り当て）, 発注1回の費用, 1箱を1週間持つ費用
ITEMS = [
    ("段ボール箱・大", 60, 0.12, 6000, 25),
    ("段ボール箱・中", 80, 0.08, 6000, 18),
    ("段ボール箱・小", 90, 0.05, 6000, 12),
    ("緩衝材ロール", 25, 0.30, 5000, 40),
    ("ストレッチフィルム", 30, 0.06, 4000, 30),
    ("梱包テープ", 20, 0.03, 3000, 35),
    ("PPバンド", 12, 0.10, 4000, 30),
    ("ラベル用紙", 10, 0.03, 3500, 60),
    ("作業手袋", 15, 0.05, 2500, 45),
    ("ウエス", 18, 0.12, 2500, 20),
    ("防錆紙", 8, 0.15, 5000, 70),
    ("洗浄液", 10, 0.20, 8000, 90),
    ("切削油", 6, 0.25, 9000, 150),
    ("保護キャップ", 14, 0.06, 3000, 25),
]


def main():
    """入力ファイルを保存する。"""
    with open(ROOT / "items.csv", "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["item", "demand_box", "size_m2", "order_yen", "holding_yen"])
        writer.writerows(ITEMS)
    settings = {"floor_m2": 70, "receipts": 6, "cycles": [1, 2, 3, 4, 6, 12]}
    (ROOT / "settings.json").write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
