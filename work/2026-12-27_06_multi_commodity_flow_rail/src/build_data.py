"""架空の入力ファイルを作る。"""

import csv
import json

from .solver import ROOT

# 区間: (距離 km、1方向の1週間の枠)。距離は実際の路線を参考に丸めた仮の値。
SEGMENTS = {
    ("札幌", "青森"): (480, 40),
    ("青森", "仙台"): (390, 40),
    ("仙台", "東京"): (350, 60),
    ("青森", "新潟"): (450, 30),
    ("新潟", "東京"): (330, 30),
    ("新潟", "金沢"): (290, 30),
    ("金沢", "大阪"): (270, 30),
    ("東京", "名古屋"): (360, 80),
    ("名古屋", "大阪"): (190, 90),
    ("大阪", "岡山"): (170, 90),
    ("岡山", "広島"): (160, 70),
    ("広島", "福岡"): (290, 70),
    ("岡山", "高松"): (70, 20),
}
SHIPMENTS = [
    ("仙台", "札幌", "12ft", 6),
    ("仙台", "名古屋", "31ft", 4),
    ("仙台", "大阪", "12ft", 7),
    ("仙台", "福岡", "31ft", 3),
    ("仙台", "高松", "12ft", 3),
    ("名古屋", "札幌", "31ft", 3),
    ("名古屋", "仙台", "12ft", 8),
    ("名古屋", "新潟", "12ft", 5),
    ("名古屋", "広島", "12ft", 6),
    ("名古屋", "福岡", "31ft", 6),
    ("名古屋", "高松", "12ft", 4),
    ("岡山", "札幌", "12ft", 6),
    ("岡山", "仙台", "31ft", 3),
    ("岡山", "東京", "31ft", 7),
    ("岡山", "新潟", "12ft", 4),
    ("岡山", "金沢", "31ft", 2),
    ("岡山", "福岡", "12ft", 9),
    ("福岡", "札幌", "31ft", 2),
    ("福岡", "東京", "31ft", 6),
    ("福岡", "東京", "12ft", 7),
    ("福岡", "名古屋", "12ft", 8),
    ("福岡", "金沢", "12ft", 5),
    ("福岡", "大阪", "31ft", 4),
    ("福岡", "仙台", "12ft", 6),
]
RAIL_YEN, STATION_YEN = 32, 1500
TRUCK_YEN, TRUCK_BASE_YEN = 290, 35000


def distances():
    """駅の組ごとの最短距離を求める。

    Returns
    -------
    dict
        (出発, 到着) から km への対応。
    """
    names = list(dict.fromkeys(n for pair in SEGMENTS for n in pair))
    far = {(i, j): 0 if i == j else 10**6 for i in names for j in names}
    for (i, j), (km, _) in SEGMENTS.items():
        far[i, j] = far[j, i] = km
    for k in names:
        for i in names:
            for j in names:
                far[i, j] = min(far[i, j], far[i, k] + far[k, j])
    return far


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
    """rail.csv、shipments.csv、settings.json を作る。"""
    far = distances()
    write(
        "rail.csv",
        [
            {
                "origin": i,
                "destination": j,
                "yen_per_slot": km * RAIL_YEN + STATION_YEN,
                "slots": slots,
            }
            for (a, b), (km, slots) in SEGMENTS.items()
            for i, j in ((a, b), (b, a))
        ],
    )
    write(
        "shipments.csv",
        [
            {
                "id": f"S{n:02}",
                "origin": i,
                "destination": j,
                "kind": kind,
                "boxes": boxes,
                "truck_yen": far[i, j] * TRUCK_YEN + TRUCK_BASE_YEN,
            }
            for n, (i, j, kind, boxes) in enumerate(SHIPMENTS, 1)
        ],
    )
    settings = {"slots": {"12ft": 2, "31ft": 5}, "per_truck": {"12ft": 2, "31ft": 1}, "trucks": 24}
    (ROOT / "settings.json").write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
