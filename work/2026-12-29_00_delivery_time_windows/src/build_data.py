"""演習用の入力データを作る。会社、店、時刻、費用はすべて架空。"""

import csv
import json
import math

from .solver import ROOT

SETTINGS = {
    "capacity": 12,
    "start": "4:00",
    "end": "13:00",
    "work_limit": 240,
    "max_stops": 4,
    "truck_yen": 15000,
    "minute_yen": 60,
}
DEPOTS = (("北センター", 9.0, 17.0, 4), ("南センター", 21.0, 5.0, 4))
STORES = (
    ("駅前店", 12.0, 12.5, 4, 25, "5:00", "6:00"),
    ("本町店", 14.5, 13.5, 3, 20, "5:30", "6:30"),
    ("市場店", 17.0, 10.5, 5, 30, "4:30", "5:30"),
    ("北山店", 5.0, 20.5, 3, 20, "6:00", "7:30"),
    ("川上店", 2.0, 15.0, 4, 25, "7:00", "8:30"),
    ("西団地店", 3.5, 9.0, 4, 25, "6:00", "7:30"),
    ("大学前店", 8.5, 6.5, 3, 20, "8:00", "9:30"),
    ("病院店", 12.5, 18.5, 2, 15, "5:30", "6:30"),
    ("空港店", 19.0, 20.0, 4, 25, "5:00", "6:30"),
    ("東ニュータウン店", 26.0, 14.0, 5, 30, "6:30", "8:00"),
    ("湾岸店", 27.5, 7.0, 4, 25, "5:00", "6:30"),
    ("港店", 24.0, 1.5, 3, 20, "6:00", "7:30"),
    ("工業団地店", 16.0, 2.0, 4, 25, "7:00", "8:00"),
    ("南台店", 20.0, 8.5, 2, 15, "6:00", "7:00"),
    ("公園前店", 23.0, 10.0, 4, 25, "8:00", "9:30"),
    ("新町店", 13.0, 8.0, 3, 20, "6:00", "7:30"),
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
    """入力の4ファイルを、案件のフォルダに書く。"""
    write("depots.csv", (("name", "x_km", "y_km", "trucks"), *DEPOTS))
    header = ("name", "x_km", "y_km", "demand", "minutes", "early", "late")
    write("stores.csv", (header, *STORES))
    places = (*DEPOTS, *STORES)
    names = [p[0] for p in places]
    table = travel_table([(p[1], p[2]) for p in places])
    rows = ((name, *row) for name, row in zip(names, table, strict=True))
    write("travel.csv", (("from", *names), *rows))
    text = json.dumps(SETTINGS, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
