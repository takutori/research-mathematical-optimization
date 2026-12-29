"""演習用の入力データを作る。町、道、ごみの量はすべて架空。"""

import csv
import json
import math

from .solver import ROOT

SETTINGS = {
    "depot": "工場",
    "trucks": 3,
    "capacity_kg": 3000,
    "drive_kmh": 25,
    "collect_kmh": 6,
}
PLACES = {
    "工場": (0.3, 0.4),
    "南町": (1.5, 0.3),
    "幸町": (2.7, 0.5),
    "旭町": (3.9, 0.3),
    "松原": (5.1, 0.5),
    "西町": (0.2, 1.6),
    "本町": (1.4, 1.4),
    "駅前": (2.6, 1.6),
    "栄町": (3.8, 1.4),
    "東町": (5.0, 1.6),
    "丘": (0.4, 2.8),
    "寺町": (1.5, 2.6),
    "新町": (2.7, 2.8),
    "緑町": (3.9, 2.6),
    "川口": (5.2, 2.7),
}
ROADS = (
    ("工場", "南町", 0),
    ("南町", "幸町", 400),
    ("幸町", "旭町", 500),
    ("旭町", "松原", 300),
    ("西町", "本町", 600),
    ("本町", "駅前", 900),
    ("駅前", "栄町", 800),
    ("栄町", "東町", 500),
    ("丘", "寺町", 300),
    ("寺町", "新町", 600),
    ("新町", "緑町", 400),
    ("緑町", "川口", 0),
    ("工場", "西町", 0),
    ("西町", "丘", 200),
    ("南町", "本町", 700),
    ("本町", "寺町", 500),
    ("幸町", "駅前", 0),
    ("駅前", "新町", 700),
    ("旭町", "栄町", 400),
    ("栄町", "緑町", 0),
    ("松原", "東町", 0),
    ("東町", "川口", 300),
    ("駅前", "緑町", 500),
)


def length(a, b):
    """2か所を結ぶ道の長さ（m）。直線の1.1倍とし、10m単位に丸める。"""
    return round(110 * math.dist(a, b)) * 10


def main():
    """入力の3ファイルを、案件のフォルダに書く。"""
    tables = {
        "places.csv": [("name", "x_km", "y_km"), *((n, *p) for n, p in PLACES.items())],
        "roads.csv": [
            ("from", "to", "meters", "waste_kg"),
            *((a, b, length(PLACES[a], PLACES[b]), kg) for a, b, kg in ROADS),
        ],
    }
    for name, rows in tables.items():
        with (ROOT / name).open("w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    text = json.dumps(SETTINGS, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
