"""演習用の入力データを作る。会社、届け先、費用はすべて架空。"""

import csv
import json
import math

from .solver import ROOT

SETTINGS = {
    "depot_km": [14, 11],
    "capacity": 10,
    "trucks": 11,
    "max_stops": 3,
    "min_drop": 2,
    "truck_yen": 20000,
    "minute_yen": 60,
    "visit_yen": 1500,
}
CUSTOMERS = (
    ("駅前タワー", 18.0, 15.0, 23, 4),
    ("湾岸マンション", 25.0, 6.0, 14, 3),
    ("北小学校", 9.0, 19.0, 7, 1),
    ("市民会館", 13.0, 17.0, 7, 2),
    ("西住宅A", 3.0, 13.0, 6, 2),
    ("西住宅B", 4.5, 8.0, 6, 2),
    ("南工場", 10.0, 3.0, 6, 2),
    ("川沿いビル", 19.0, 4.0, 6, 2),
    ("東病院", 26.0, 13.0, 6, 1),
    ("公園管理棟", 7.0, 14.5, 3, 1),
    ("丘の上団地", 23.5, 18.5, 5, 2),
)


def drive(a, b):
    """2か所の間の移動時間（分）。道のりは直線の1.3倍、時速30km、駐車に3分とする。"""
    return math.ceil(1.3 * math.dist(a, b) / 30 * 60) + 3


def travel_table(places):
    """位置の並びから、移動時間の表を作る。対角は0。"""
    size = range(len(places))
    return tuple(tuple(0 if i == j else drive(places[i], places[j]) for j in size) for i in size)


def write(name, rows):
    """CSV を、案件のフォルダに書く。"""
    with (ROOT / name).open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(rows)


def main():
    """入力の3ファイルを、案件のフォルダに書く。"""
    write("customers.csv", (("name", "x_km", "y_km", "demand", "max_visits"), *CUSTOMERS))
    names = ["資材センター", *(c[0] for c in CUSTOMERS)]
    table = travel_table([tuple(SETTINGS["depot_km"]), *((c[1], c[2]) for c in CUSTOMERS)])
    rows = ((name, *row) for name, row in zip(names, table, strict=True))
    write("travel.csv", (("from", *names), *rows))
    text = json.dumps(SETTINGS, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
