"""演習用の入力データを作る。会社、工場、荷物、費用はすべて架空。"""

import csv
import json
import math

from .solver import ROOT

SETTINGS = {
    "capacity": 8,
    "trucks": 5,
    "max_jobs": 4,
    "start": "7:00",
    "end": "17:00",
    "truck_yen": 18000,
    "minute_yen": 60,
}
PLACES = (
    ("車庫", 12.0, 10.0),
    ("鋳造工場", 3.0, 16.0),
    ("加工工場", 10.0, 17.0),
    ("塗装工場", 21.0, 16.0),
    ("組立工場", 24.0, 7.0),
    ("部品倉庫", 13.0, 3.0),
    ("梱包センター", 4.0, 5.0),
)
JOBS = (
    ("A", "鋳造工場", "加工工場", 5, 15, "7:30", "9:00"),
    ("B", "鋳造工場", "塗装工場", 3, 10, "7:30", "9:15"),
    ("C", "加工工場", "塗装工場", 5, 15, "8:30", "10:30"),
    ("D", "塗装工場", "組立工場", 6, 15, "9:30", "11:30"),
    ("E", "部品倉庫", "組立工場", 4, 10, "8:00", "9:30"),
    ("F", "部品倉庫", "加工工場", 3, 10, "8:00", "10:00"),
    ("G", "組立工場", "梱包センター", 5, 15, "11:00", "13:30"),
    ("H", "組立工場", "部品倉庫", 3, 10, "11:00", "13:30"),
    ("I", "梱包センター", "鋳造工場", 4, 10, "9:00", "12:00"),
    ("J", "加工工場", "組立工場", 4, 10, "12:00", "15:00"),
    ("K", "塗装工場", "梱包センター", 3, 10, "12:00", "15:30"),
    ("L", "鋳造工場", "加工工場", 6, 15, "13:00", "15:30"),
)


def drive(a, b):
    """2か所の間の移動時間（分）。道のりは直線の1.3倍、時速35km、出入りに5分とする。"""
    return 0 if a == b else math.ceil(1.3 * math.dist(a, b) / 35 * 60) + 5


def travel_table(spots):
    """位置の並びから、移動時間の表を作る。"""
    return tuple(tuple(drive(a, b) for b in spots) for a in spots)


def write(name, rows):
    """CSV を、案件のフォルダに書く。"""
    with (ROOT / name).open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(rows)


def main():
    """入力の4ファイルを、案件のフォルダに書く。"""
    write("places.csv", (("name", "x_km", "y_km"), *PLACES))
    write("jobs.csv", (("name", "origin", "dest", "load", "minutes", "ready", "due"), *JOBS))
    names, table = [p[0] for p in PLACES], travel_table([p[1:] for p in PLACES])
    rows = ((name, *row) for name, row in zip(names, table, strict=True))
    write("travel.csv", (("from", *names), *rows))
    text = json.dumps(SETTINGS, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
