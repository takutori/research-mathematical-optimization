"""車ごとの積み付け表と、積載率の図を作る。"""

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .solver import (
    KINDS,
    ROOT,
    SCALES,
    UNITS,
    amount_text,
    by_hand,
    read_data,
    solve,
    total,
)

PLAN = ("最適な積み合わせ（基本条件）", "output/optimal_plan.png")
GROUPS = {"重くて小さい": "#2a78d6", "かさばる": "#eb6834", "ばら積み": "#1baf7a"}


def group(item):
    """荷物を、図の色分けのために3つに分ける。

    パレットに載せないものを「ばら積み」、1m³あたり300kg以上を「重くて小さい」、
    残りを「かさばる」とする。
    """
    weight, volume, pallets = item.amounts
    if not pallets:
        return "ばら積み"
    return "重くて小さい" if weight * SCALES[1] >= 300 * volume else "かさばる"


def plan_rows(data, loads, left=()):
    """1行が一つの荷物の、積み付け表にする。

    Parameters
    ----------
    data : Data
        入力。
    loads : iterable of tuple
        (車種, 荷物の番号の組) の並び。
    left : iterable of int
        積み残す荷物。

    Returns
    -------
    pandas.DataFrame
        車の番号、車種、荷物、重さ（kg）、体積（m³）、パレット（枚）。
    """
    rows = []
    for number, (vehicle, chosen) in enumerate([*loads, (None, left)], 1):
        for i in chosen:
            weight, volume, pallets = data.items[i].amounts
            rows.append(
                {
                    "car": number if vehicle else "",
                    "vehicle": vehicle.name if vehicle else "積み残し",
                    "item": data.items[i].name,
                    "weight_kg": weight,
                    "volume_m3": volume / SCALES[1],
                    "pallets": pallets,
                }
            )
    return pd.DataFrame(rows)


def car_rows(data, loads):
    """1行が1台の、種類ごとの量と上限の表にする。"""
    rows = []
    for number, (vehicle, chosen) in enumerate(loads, 1):
        row = {"car": number, "vehicle": vehicle.name, "cost_yen": vehicle.cost}
        limit, amounts = data.limit(vehicle), total(data, chosen)
        for k, name in enumerate(KINDS):
            row[f"{name}（{UNITS[k]}）"] = amounts[k] / SCALES[k]
            row[f"{name}の上限"] = limit[k] / SCALES[k]
            row[f"{name}の割合（%）"] = round(100 * amounts[k] / limit[k], 1)
        rows.append(row)
    return pd.DataFrame(rows)


def plan_picture(data, loads, path, title):
    """車ごとに、重さ・体積・パレットの3本の帯で、上限に対する割合を描く。

    Parameters
    ----------
    data : Data
        入力。
    loads : sequence of tuple
        (車種, 荷物の番号の組) の並び。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(
        len(loads), 1, figsize=(16, 1.4 + 2.15 * len(loads)), sharex=True, squeeze=False
    )
    for number, (ax, (vehicle, chosen)) in enumerate(zip(axes[:, 0], loads, strict=True), 1):
        limit, amounts = data.limit(vehicle), total(data, chosen)
        order = sorted(chosen, key=lambda i: (list(GROUPS).index(group(data.items[i])), i))
        for k in range(len(KINDS)):
            ax.barh(k, 100, 0.74, color="#eceff2", zorder=0)
            at = 0
            for i in order:
                width = 100 * data.items[i].amounts[k] / limit[k]
                color = GROUPS[group(data.items[i])]
                ax.barh(k, width, 0.74, at, color=color, ec="white", lw=1.5, zorder=2)
                name = data.items[i].name
                if width > 1.05 * len(name) + 0.6:
                    style = {"ha": "center", "va": "center", "fontsize": 10, "color": "white"}
                    ax.text(at + width / 2, k, name, zorder=3, **style)
                at += width
            text = f"{amount_text(k, amounts[k])} / {amount_text(k, limit[k])}"
            style = {"va": "center", "fontsize": 11.5, "color": draw.INK}
            ax.text(101, k, f"{at:.1f}%", weight="bold", **style)
            ax.text(107, k, text, **style)
        ax.axvline(100, color="#b3401a", lw=1.6, zorder=4)
        ax.set_yticks(range(len(KINDS)), KINDS, fontsize=11.5)
        ax.set(xlim=(0, 123), ylim=(2.5, -0.55))
        head = f"{number}台目　{vehicle.name}（{vehicle.cost:,}円）"
        ax.set_title(head, loc="left", fontsize=13, color=draw.INK)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        ax.tick_params(length=0)
    axes[-1, 0].set_xticks(range(0, 101, 20), [f"{v}%" for v in range(0, 101, 20)])
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in GROUPS.values()]
    fig.legend(handles, GROUPS, ncols=3, frameon=False, loc="lower left", bbox_to_anchor=(0.03, 0))
    note = "3本の帯は別々の単位で、足し合わせない。赤い線（上限）を、3本とも超えなければ載る。"
    fig.text(0.42, 0.012, note, fontsize=11.5, color=draw.INK)
    cost = sum(v.cost for v, _ in loads)
    text = f"{title}：{len(loads)}台、{cost:,}円"
    fig.suptitle(text, x=0.012, ha="left", fontsize=17, color=draw.INK)
    fig.tight_layout(rect=(0, 0.03, 1, 0.99))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found = solve(data)
    now, now_left = by_hand(data)
    rows, cars = plan_rows(data, found.loads, found.left), car_rows(data, found.loads)
    rows.to_csv(ROOT / "output/loading_plan.csv", index=False, encoding="utf-8-sig")
    cars.to_csv(ROOT / "output/vehicle_loads.csv", index=False, encoding="utf-8-sig")
    title = "ベクトルパッキング（トラックの積み合わせ）の最適解・基本条件"
    plan_picture(data, found.loads, ROOT / PLAN[1], title)
    old_path = ROOT / "output/current_plan.png"
    old_title = "ベクトルパッキング（トラックの積み合わせ）の今のやり方・基本条件"
    plan_picture(data, now, old_path, old_title)
    both = pd.DataFrame(
        [
            {
                "plan": name,
                "cost_yen": sum(v.cost for v, _ in loads),
                "cars": len(loads),
                "vehicles": " ".join(v.name for v, _ in loads),
                "left": len(left),
            }
            for name, loads, left in (
                ("今のやり方", now, now_left),
                ("提案", found.loads, found.left),
            )
        ]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    old, new = both.iloc[0], both.iloc[1]
    tiles = [
        ("車の費用", f"{old['cost_yen']:,} → {new['cost_yen']:,} 円"),
        ("車の台数", f"{old['cars']} → {new['cars']} 台"),
        ("積み残し", f"{old['left']} → {new['left']} 件"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "トラックの積み合わせ（ベクトルパッキング）の計画",
        tiles,
        {},
        {
            "車ごとの積載": cars,
            "積み付け表": rows,
            "今のやり方の積み付け表": plan_rows(data, now, now_left),
            "比較": both,
        },
        [(PLAN[0], ROOT / PLAN[1]), ("今のやり方", old_path)],
    )


if __name__ == "__main__":
    main()
