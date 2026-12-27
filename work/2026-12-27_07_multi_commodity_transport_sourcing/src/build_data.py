"""架空の入力ファイルを作る。"""

import csv
import json

from .solver import ROOT

PRODUCTS = {
    "緑茶": 1500,
    "麦茶": 1100,
    "水": 1300,
    "炭酸水": 700,
    "コーヒー": 600,
    "スポーツ飲料": 450,
    "果汁飲料": 260,
    "紅茶": 180,
}
SHARE = {"北海道": 5, "東北": 9, "関東": 34, "中部": 14, "関西": 18, "中国四国": 10, "九州": 10}
PLANTS = {"茨城": 2000, "静岡": 1900, "兵庫": 1800, "福岡": 1150}
# パレット1枚の運賃（円）。
FREIGHT = {
    "茨城": (7800, 3600, 1500, 3700, 5200, 7400, 9800),
    "静岡": (9600, 5200, 2300, 1900, 3300, 5600, 8300),
    "兵庫": (11500, 7400, 5000, 3200, 1500, 2700, 5400),
    "福岡": (15200, 11600, 9400, 7500, 5300, 3300, 1500),
}
# 工場が作れる製品と、パレット1枚を作る時間（分）。
MINUTES = {
    "茨城": {"緑茶": 9, "麦茶": 9, "水": 7, "炭酸水": 10, "コーヒー": 12, "果汁飲料": 13},
    "静岡": {"緑茶": 8, "麦茶": 9, "コーヒー": 12, "紅茶": 10, "スポーツ飲料": 10},
    "兵庫": {"緑茶": 10, "水": 7, "炭酸水": 9, "スポーツ飲料": 9, "果汁飲料": 12, "紅茶": 11},
    "福岡": {"緑茶": 10, "麦茶": 10, "水": 8, "炭酸水": 11, "スポーツ飲料": 11, "コーヒー": 13},
}
# 切り替えの洗浄と準備に使う時間（分）。
SETUP = {
    "緑茶": 480,
    "麦茶": 480,
    "水": 300,
    "炭酸水": 720,
    "コーヒー": 960,
    "スポーツ飲料": 600,
    "果汁飲料": 1200,
    "紅茶": 480,
}


def write(name, rows):
    """辞書の並びを CSV に保存する。

    Parameters
    ----------
    name : str
        ファイル名。
    rows : list of dict
        行。
    """
    with open(ROOT / name, "w", encoding="utf-8-sig", newline="") as file:
        table = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
        table.writeheader()
        table.writerows(rows)


def main():
    """demand.csv、freight.csv、lines.csv、settings.json を作る。"""
    write(
        "demand.csv",
        [
            {"region": r, "product": k, "pallets": round(total * share / 100)}
            for k, total in PRODUCTS.items()
            for r, share in SHARE.items()
        ],
    )
    write(
        "freight.csv",
        [
            {"plant": p, "region": r, "yen_per_pallet": yen}
            for p, row in FREIGHT.items()
            for r, yen in zip(SHARE, row, strict=True)
        ],
    )
    write(
        "lines.csv",
        [
            {
                "plant": p,
                "product": k,
                "minutes_per_pallet": minutes,
                "setup_minutes": SETUP[k],
                "setup_yen": 1000 * SETUP[k] // 2,
                "min_pallets": 150,
            }
            for p, row in MINUTES.items()
            for k, minutes in row.items()
        ],
    )
    settings = {"capacity_minutes": {p: 10 * v for p, v in PLANTS.items()}}
    (ROOT / "settings.json").write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
