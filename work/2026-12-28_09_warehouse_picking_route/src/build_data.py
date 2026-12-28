"""演習用の入力データを作る。倉庫、品物、注文はすべて架空。"""

import csv
import json
import random

from .solver import ROOT, Pick

SETTINGS = {
    "aisles": 8,
    "bays": 10,
    "aisle_m": 4,
    "bay_m": 2,
    "middle": 5,
    "heavy_first": True,
}
BLOCKED = ((4, 2), (6, 7))


def random_picks(rng, count, heavy=0.25, aisles=8, bays=10):
    """棚の場所と、重い品かどうかを、乱数で決めた注文を作る。棚の場所は重ならない。"""
    spots = rng.sample([(a, b) for a in range(1, aisles + 1) for b in range(1, bays + 1)], count)
    kinds = [k < round(count * heavy) for k in range(count)]
    rng.shuffle(kinds)
    rows = sorted(zip(spots, kinds, strict=True))
    return tuple(Pick(f"品{k + 1:02d}", a, b, w) for k, ((a, b), w) in enumerate(rows))


def main():
    """入力の3ファイルを、案件のフォルダに書く。"""
    picks = random_picks(random.Random(7), 24)
    with (ROOT / "picks.csv").open("w", encoding="utf-8", newline="") as f:
        rows = [(p.item, p.aisle, p.bay, int(p.heavy)) for p in picks]
        names = ("item", "aisle", "bay", "heavy")
        csv.writer(f, lineterminator="\n").writerows((names, *rows))
    with (ROOT / "blocked.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows((("aisle", "after_bay"), *BLOCKED))
    text = json.dumps(SETTINGS, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
