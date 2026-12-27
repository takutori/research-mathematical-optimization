"""演習用の注文と治具を作る。"""

import csv
import json
import random

from .solver import ROOT, Data

SEED = 1001
# 治具から (使われやすさ, 個数) への対応。J10 から J12 は、よく使うので2個ずつある。
JIGS = {f"J{n:02}": (5, 1) if n <= 9 else (9, 2) for n in range(1, 13)}


def sample(rng, count, machines=5, slots=10, share=0.3, urgent=0.3):
    """乱数で1週間分の入力を作る。

    Parameters
    ----------
    rng : random.Random
        乱数。
    count : int
        注文の数。
    machines, slots : int
        機械の台数と、通常の勤務で使える枠の数。
    share : float
        荒削りの割合。精密も同じ割合にする。0.5まで。
    urgent : float
        納期の付く注文の割合。

    Returns
    -------
    Data
        入力。
    """
    names, weights = list(JIGS), [w for w, _ in JIGS.values()]
    half = int(count * share)
    kinds = ["荒削り"] * half + ["精密"] * half + ["ふつう"] * (count - 2 * half)
    rng.shuffle(kinds)
    orders = {}
    for n, kind in enumerate(kinds, 1):
        jigs, size = [], rng.choice((1, 1, 2, 2))
        while len(jigs) < size:
            jig = rng.choices(names, weights)[0]
            if jig not in jigs:
                jigs.append(jig)
        due = rng.choice((4, 6, 8)) if rng.random() < urgent else None
        orders[f"M{n:02}"] = (tuple(sorted(jigs)), due, kind)
    return Data(orders, {j: c for j, (_, c) in JIGS.items()}, machines, slots)


def write(name, header, rows):
    """表を CSV に保存する。"""
    with open(ROOT / name, "w", encoding="utf-8-sig", newline="") as file:
        table = csv.writer(file, lineterminator="\n")
        table.writerow(header)
        table.writerows(rows)


def main():
    """基本条件の入力ファイルを作る。"""
    data = sample(random.Random(SEED), 36)
    write(
        "orders.csv",
        ["order", "jigs", "due_slot", "kind"],
        [[i, ";".join(jigs), due or "", kind] for i, (jigs, due, kind) in data.orders.items()],
    )
    write("jigs.csv", ["jig", "copies"], data.jigs.items())
    settings = {"machines": data.machines, "slots": data.slots}
    text = json.dumps(settings, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "settings.json").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
