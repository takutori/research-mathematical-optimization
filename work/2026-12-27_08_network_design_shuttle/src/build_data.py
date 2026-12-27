"""架空の入力ファイルを作る。"""

import csv
import json

from .solver import ROOT

# 1日で走れる距離だけを載せる。倉庫どうしは両方向。
FROM_PLANT = {
    "栃木工場": {"仙台": 260, "埼玉": 90, "名古屋": 430},
    "静岡工場": {"仙台": 530, "埼玉": 190, "名古屋": 190, "大阪": 360},
    "岡山工場": {"名古屋": 360, "大阪": 180, "広島": 160, "福岡": 440},
}
BETWEEN = {
    ("仙台", "埼玉"): 330,
    ("埼玉", "名古屋"): 350,
    ("埼玉", "大阪"): 530,
    ("名古屋", "大阪"): 180,
    ("名古屋", "広島"): 510,
    ("大阪", "広島"): 330,
    ("広島", "福岡"): 280,
}
# 1週間に送るパレットの枚数。
DEMAND = {
    "栃木工場": {"仙台": 21, "埼玉": 58, "名古屋": 19, "大阪": 26, "広島": 7, "福岡": 11},
    "静岡工場": {"仙台": 9, "埼玉": 37, "名古屋": 23, "大阪": 28, "広島": 6, "福岡": 13},
    "岡山工場": {"仙台": 5, "埼玉": 34, "名古屋": 15, "大阪": 30, "広島": 14, "福岡": 20},
}
BAYS = {"仙台": 4, "埼玉": 12, "名古屋": 9, "大阪": 9, "広島": 5, "福岡": 5}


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
    lanes = {(p, w): km for p, row in FROM_PLANT.items() for w, km in row.items()}
    for (i, j), km in BETWEEN.items():
        lanes |= {(i, j): km, (j, i): km}
    write(
        "lanes.csv",
        [
            {"origin": i, "destination": j, "km": km, "yen_per_trip": 25000 + 200 * km}
            for (i, j), km in lanes.items()
        ],
    )
    write(
        "demand.csv",
        [
            {"plant": p, "warehouse": w, "pallets": b}
            for p, row in DEMAND.items()
            for w, b in row.items()
        ],
    )
    settings = {
        "pallets_per_trip": 16,
        "handling_yen_per_pallet": 500,
        "max_trips": 38,
        "arrivals_per_week": BAYS,
    }
    (ROOT / "settings.json").write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
