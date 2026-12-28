"""集める順番の明細と、倉庫の地図の図を作る。"""

from dataclasses import replace
from itertools import pairwise

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .solver import ROOT, audit, read_data, s_shape, solve

PLAN = ("最適な集め方（基本条件）", "output/optimal_plan.png")
HEAVY, LIGHT, ROUTE = "#b3401a", "#2a78d6", "#12805c"


def plan_rows(data, order):
    """1行が一つの立ち寄り先の明細にする。

    Parameters
    ----------
    data : Data
        入力。
    order : sequence of int
        立ち寄る順。

    Returns
    -------
    pandas.DataFrame
        順番、品、通路、棚、重い品か、前の点からの距離、歩いた距離の累計。最後の行は作業台。
    """
    rows, total = [], 0
    for k, (a, b) in enumerate(pairwise([0, *order, 0]), 1):
        stop, leg = data.stops[b], data.distance[a, b]
        total += leg
        rows.append(
            {
                "no": k if b else "",
                "item": "、".join(stop.items) if b else "作業台に戻る",
                "aisle": stop.spot[1] if b else "",
                "bay": stop.spot[2] if b else "",
                "heavy": int(stop.heavy) if b else "",
                "leg_m": leg,
                "total_m": total,
            }
        )
    return pd.DataFrame(rows)


def position(data, spot):
    """倉庫のグラフの点の、図の上の位置（m）。"""
    kind, a, b = spot
    return (a - 1) * data.aisle_m, (b + 0.5 if kind == "角" and b else b) * data.bay_m


def warehouse(ax, data, order, title):
    """棚と通れない所を描き、歩く道と集める順を重ねる。"""
    for a in range(1, data.aisles + 1):
        for b in range(1, data.bays + 1):
            x, y = position(data, ("棚", a, b))
            for side in (-1.35, 0.75):
                shape = {"fc": "#eceff2", "ec": "white", "lw": 1.2, "zorder": 0}
                ax.add_patch(plt.Rectangle((x + side, y - 0.9), 0.6, 1.8, **shape))
        ax.text((a - 1) * data.aisle_m, -2.1, f"通路{a}", ha="center", fontsize=11, color="#666666")
    for a, b in data.blocked:
        x = (a - 1) * data.aisle_m
        ax.text(
            x, (b + 0.5) * data.bay_m, "×", ha="center", va="center", fontsize=22, color="#111111"
        )
    path = [position(data, s) for s in audit(data, order)[1]]
    for (x0, y0), (x1, y1) in pairwise(path):
        length = max(abs(x1 - x0) + abs(y1 - y0), 1e-9)
        # 進む向きの右側に少しずらし、行きと帰りの線を分ける。
        dx, dy = 0.28 * (y1 - y0) / length, -0.28 * (x1 - x0) / length
        ax.annotate(
            "",
            (x1 + dx, y1 + dy),
            (x0 + dx, y0 + dy),
            arrowprops={"arrowstyle": "-|>", "color": ROUTE, "lw": 1.5, "shrinkA": 0, "shrinkB": 0},
            zorder=1,
        )
    for k, i in enumerate(order, 1):
        x, y = position(data, data.stops[i].spot)
        color = HEAVY if data.stops[i].heavy else LIGHT
        ax.scatter([x], [y], s=250, color=color, zorder=3)
        ax.text(x, y, k, ha="center", va="center", color="white", fontsize=10.5, zorder=4)
    box = {"boxstyle": "round,pad=0.3", "fc": draw.INK, "ec": "none"}
    ax.text(0, 0, "台", ha="center", va="center", color="white", fontsize=11, bbox=box, zorder=4)
    ax.set_title(title, loc="left", fontsize=15, color=draw.INK)
    top = (data.bays + 1.5) * data.bay_m
    ax.set(xlim=(-2, (data.aisles - 1) * data.aisle_m + 2), ylim=(-2.6, top), aspect="equal")
    ax.axis("off")


def plan_picture(data, plans, path, title):
    """案ごとに、倉庫の地図の上の歩く道と、集める順を描く。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        案の名前から立ち寄る順への対応。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    wide = 13.5 if len(plans) == 1 else 22
    fig, axes = plt.subplots(1, len(plans), figsize=(wide, 11.5), squeeze=False)
    for ax, (name, order) in zip(axes[0], plans.items(), strict=True):
        warehouse(ax, data, order, f"{name}：{audit(data, order)[0]:.0f}m")
    fig.suptitle(title, x=0.02, ha="left", fontsize=18, color=draw.INK)
    note = "数字は集める順。赤は重い品（先に集める）、青は軽い品。× は通れない所。台は作業台。"
    fig.text(0.02, 0.012, note, fontsize=12.5, color=draw.INK)
    fig.tight_layout(rect=(0, 0.03, 1, 0.98))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    now, best = s_shape(data), solve(data).order
    rows, old = plan_rows(data, best), plan_rows(data, now)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    title = f"倉庫のピッキングの順番（{len(data.picks)}品、重い品が先）"
    plan_picture(data, {"最適な集め方": best}, ROOT / PLAN[1], title)
    path = ROOT / "output/plan_comparison.png"
    plan_picture(data, {"今のやり方（S字）": now, "提案": best}, path, f"{title}：今と提案")
    free = replace(data, heavy_first=False)
    before, after, loose = audit(data, now)[0], audit(data, best)[0], solve(free).value
    tiles = [
        ("歩く距離", f"{before:.0f} → {after:.0f} m"),
        ("今のやり方より", f"{1 - after / before:.1%} 減"),
        ("重い品を先にしなければ", f"{loose:.0f} m"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "倉庫のピッキングの順番",
        tiles,
        {},
        {"提案の順番": rows, "今のやり方の順番": old},
        [(PLAN[0], ROOT / PLAN[1]), ("今のやり方との比較", path)],
    )


if __name__ == "__main__":
    main()
