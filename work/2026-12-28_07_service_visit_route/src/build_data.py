"""演習用の入力データを作る。会社、客先、時刻はすべて架空。"""

import csv
import json
import math

from .solver import ROOT, minute_of

SETTINGS = {
    "office_km": [8, 6],
    "start": "9:00",
    "end": "17:30",
    "lunch_from": "11:30",
    "lunch_to": "13:00",
    "lunch_minutes": 60,
}
COLUMNS = ("name", "x_km", "y_km", "minutes", "early", "late", "points", "must")
CUSTOMERS = (
    ("市民病院", 3.5, 8.5, 60, "9:00", "10:30", 5, 1),
    ("駅前銀行", 9.0, 7.5, 40, "15:00", "16:00", 4, 1),
    ("東スーパー", 13.5, 8.0, 40, "9:00", "10:30", 4, 0),
    ("港の倉庫", 14.5, 2.5, 60, "13:00", "16:30", 5, 0),
    ("第一小学校", 5.0, 3.0, 40, "15:30", "16:30", 3, 0),
    ("ホテル川辺", 10.5, 10.0, 50, "10:30", "14:30", 4, 0),
    ("西図書館", 1.5, 5.0, 30, "9:00", "17:00", 2, 0),
    ("中央ビル", 8.5, 4.5, 40, "9:00", "17:00", 3, 0),
    ("レストラン南", 7.0, 1.0, 30, "14:00", "17:00", 3, 0),
    ("体育館", 12.0, 5.5, 50, "9:00", "12:00", 3, 0),
    ("老人ホーム丘", 2.5, 11.0, 40, "13:30", "15:30", 4, 0),
    ("印刷工場", 11.5, 1.5, 50, "9:00", "17:00", 3, 0),
    ("研究所", 14.0, 10.5, 60, "10:00", "15:00", 4, 0),
    ("保育園", 6.0, 7.0, 30, "13:00", "14:30", 3, 0),
    ("市役所", 7.0, 9.5, 40, "9:00", "16:00", 3, 0),
    ("クリニック", 10.0, 4.0, 30, "12:30", "14:00", 4, 0),
)


def drive(a, b):
    """2か所の間の移動時間（分）。道のりは直線の1.3倍、時速25km、駐車に3分とする。"""
    return math.ceil(1.3 * math.dist(a, b) / 25 * 60) + 3


def travel_table(places):
    """位置の並びから、移動時間の表を作る。対角は0。同じ位置の別の客先は、駐車の3分だけかかる。"""
    size = range(len(places))
    return tuple(tuple(0 if i == j else drive(places[i], places[j]) for j in size) for i in size)


def main():
    """入力の3ファイルを、案件のフォルダに書く。"""
    for row in CUSTOMERS:
        assert minute_of(row[4]) <= minute_of(row[5])
    with (ROOT / "customers.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows((COLUMNS, *CUSTOMERS))
    names = ["営業所", *(c[0] for c in CUSTOMERS)]
    table = travel_table([tuple(SETTINGS["office_km"]), *((c[1], c[2]) for c in CUSTOMERS)])
    with (ROOT / "travel.csv").open("w", encoding="utf-8", newline="") as f:
        rows = ((a, *row) for a, row in zip(names, table, strict=True))
        csv.writer(f, lineterminator="\n").writerows((("from", *names), *rows))
    text = json.dumps(SETTINGS, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
