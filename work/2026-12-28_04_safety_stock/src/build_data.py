"""架空の製品と工程の入力ファイルを作る。"""

import csv
import json

from .solver import ROOT

# 製品, 1日の需要の標準偏差, 納期, 1個の体積, 工程ごとの生産日数, 工程ごとの1個の値打ち（円）
PRODUCTS = [
    ("シリンダA", 24, 3, 6.0, (1, 2, 1, 3, 4, 14), (15000, 12000, 7000, 6000, 4500, 1800)),
    ("シリンダB", 10, 7, 9.0, (1, 3, 1, 3, 6, 18), (26000, 21000, 13000, 11000, 8000, 3000)),
    ("バルブC", 40, 2, 1.5, (1, 1, 1, 2, 3, 10), (6000, 4800, 3300, 2700, 2000, 700)),
    ("ポンプD", 6, 10, 14.0, (2, 4, 2, 4, 7, 20), (62000, 50000, 30000, 26000, 19000, 7000)),
]
# 工程（お客さんに近い順）, 棚の費用, 棚の容量, 置けるか
STAGES = [
    ("検査・梱包", 30000, 1500, 1),
    ("組立", 25000, 1200, 1),
    ("研磨", 25000, 1000, 0),
    ("熱処理", 20000, 1600, 1),
    ("機械加工", 20000, 1600, 1),
    ("素材調達", 15000, 3500, 1),
]
# 1か月持つ費用は、値打ちの2%とする。
RATE = 0.02


def write(name, header, rows):
    """表を CSV に保存する。"""
    with open(ROOT / name, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def main():
    """入力ファイルを保存する。"""
    header = ["product", "sigma_pcs", "promise_days", "volume_l"]
    write("products.csv", header, [p[:4] for p in PRODUCTS])
    write("stages.csv", ["stage", "shelf_yen", "capacity_l", "allowed"], STAGES)
    routes = [
        (p[0], stage[0], days, round(price * RATE))
        for p in PRODUCTS
        for stage, days, price in zip(STAGES, p[4], p[5], strict=True)
    ]
    write("routes.csv", ["product", "stage", "days", "holding_yen"], routes)
    settings = json.dumps({"z": 1.645, "max_shelves": 3}, indent=2)
    (ROOT / "settings.json").write_text(settings + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
