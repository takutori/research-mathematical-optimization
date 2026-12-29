"""演習用の入力データを作る。荷主、地点、便はすべて架空。"""

import csv
import json
import math

from .solver import ROOT

SETTINGS = {
    "trucks": 12,
    "speed_kmh": 60,
    "handling_minutes": 90,
    "drive_limit_minutes": 540,
    "duty_limit_minutes": 780,
}
PLACES = {
    "港": (40, 20),
    "空港": (95, 10),
    "市場": (15, 75),
    "工業団地": (75, 60),
    "内陸": (125, 50),
    "東倉庫": (175, 25),
    "北工場": (55, 130),
    "高原": (130, 120),
    "東港": (205, 90),
}
LOADS = (
    ("食品A", "港", "高原", 2),
    ("食品B", "高原", "市場", 1),
    ("飲料", "北工場", "空港", 2),
    ("紙", "工業団地", "東港", 2),
    ("鉄鋼", "東港", "北工場", 2),
    ("木材", "高原", "工業団地", 2),
    ("家電", "空港", "東倉庫", 2),
    ("衣料", "東倉庫", "港", 1),
    ("部品A", "港", "内陸", 3),
    ("部品B", "内陸", "北工場", 1),
    ("青果", "市場", "東倉庫", 2),
    ("薬品", "内陸", "市場", 1),
    ("日用品", "東港", "空港", 1),
    ("機械", "北工場", "港", 2),
)


def distance(a, b):
    """2地点の道のり（km）。直線の1.2倍とし、1km単位に切り上げる。"""
    return math.ceil(1.2 * math.dist(a, b))


def main():
    """入力の4ファイルを、案件のフォルダに書く。"""
    names = list(PLACES)
    tables = {
        "places.csv": [("name", "x_km", "y_km"), *((n, *p) for n, p in PLACES.items())],
        "distances.csv": [
            ("from", *names),
            *((a, *(distance(PLACES[a], PLACES[b]) for b in names)) for a in names),
        ],
        "loads.csv": [("shipper", "from", "to", "count"), *LOADS],
    }
    for name, rows in tables.items():
        with (ROOT / name).open("w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    text = json.dumps(SETTINGS, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
