"""架空の入力ファイルを作る。"""

import csv
import json
import random

from .solver import ROOT

SEED = 20261227
# 拠点ごとの荷物の多さの目安。
SCALE = {"仙台": 3, "新潟": 2, "東京": 10, "名古屋": 6, "大阪": 8, "広島": 3, "福岡": 4}
# 一晩で走れる区間の距離。両方向。
KM = {
    ("仙台", "新潟"): 240,
    ("仙台", "東京"): 360,
    ("新潟", "東京"): 330,
    ("新潟", "名古屋"): 440,
    ("新潟", "大阪"): 580,
    ("東京", "名古屋"): 350,
    ("東京", "大阪"): 500,
    ("名古屋", "大阪"): 180,
    ("名古屋", "広島"): 510,
    ("大阪", "広島"): 330,
    ("大阪", "福岡"): 610,
    ("広島", "福岡"): 280,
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
    """lanes.csv、demand.csv、settings.json を作る。"""
    rng = random.Random(SEED)
    both = [(i, j, km) for (i, j), km in KM.items()] + [(j, i, km) for (i, j), km in KM.items()]
    write(
        "lanes.csv",
        [
            {"origin": i, "destination": j, "km": km, "yen_per_truck": 15000 + 250 * km}
            for i, j, km in both
        ],
    )
    write(
        "demand.csv",
        [
            {
                "origin": i,
                "destination": j,
                "boxes": max(1, round(0.3 * a * b * rng.uniform(0.7, 1.3))),
            }
            for i, a in SCALE.items()
            for j, b in SCALE.items()
            if i != j
        ],
    )
    settings = {
        "boxes_per_truck": 16,
        "handling_yen_per_box": 400,
        "max_trucks": 38,
        "max_transfers": 2,
        "transfer_capacity": {
            "仙台": 20,
            "新潟": 20,
            "東京": 55,
            "名古屋": 50,
            "大阪": 80,
            "広島": 20,
            "福岡": 20,
        },
        "hub_of": {
            "仙台": "東京",
            "新潟": "東京",
            "東京": "東京",
            "名古屋": "大阪",
            "大阪": "大阪",
            "広島": "大阪",
            "福岡": "大阪",
        },
    }
    (ROOT / "settings.json").write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
