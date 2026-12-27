"""問題文の説明図と、最適解の図を作る。"""

import math

import pandas as pd
from matplotlib.patches import Rectangle

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .report import PAINT
from .solver import KINDS, ROOT, conflicts, read_data, slot_name

COLORS = ["#a8cdf5", "#f6c6b0", "#a9dfc8", "#f3dc8f", "#d3c2ee", "#f4bcd0", "#c9d8a0", "#c9c9c9"]


def workflow():
    """毎週の業務の流れを描く。"""
    fig, ax = canvas(13, 2.4)
    steps = [
        "木曜\n翌週の注文を締め切る",
        "治具と機械の\n空きを確かめる",
        "注文を入れる\n半日枠を決める",
        "担当者が確かめて\n作業者を手配する",
    ]
    for n, text in enumerate(steps):
        x = 1.6 + 3.25 * n
        box(ax, x, 1.2, 2.5, 1.2, text, PALE if n == 2 else BLUE)
        if n < 3:
            arrow(ax, (x + 1.3, 1.2), (x + 1.92, 1.2))
    save(fig, ROOT / "img/workflow.png")


def rules():
    """一つの枠に一緒に入れられる例と、入れられない例を描く。"""
    fig, ax = canvas(13, 4.4)
    groups = [
        (0.3, "入れられる", GREEN, [("M03", "J03 J12", 2), ("M19", "J06 J12", 1), ("M11", "J02 J09", 1)],
         "J12は2個ある。\nふつうは、精密と一緒でよい"),
        (4.6, "治具が足りない", GOLD, [("M01", "J01 J03", 2), ("M05", "J03 J12", 1)],
         "1個しかないJ03を、\n両方が使う"),
        (8.9, "加工の種類が合わない", GOLD, [("M02", "J01", 0), ("M11", "J02 J09", 1)],
         "荒削りの振動が、\n精密の仕上がりを乱す"),
    ]
    for x, title, color, orders, note in groups:
        ax.text(x, 4.0, title, fontsize=14, color=color)
        ax.add_patch(Rectangle((x, 1.35), 3.8, 2.4, fc="none", ec=color, lw=1.5))
        for n, (name, jigs, kind) in enumerate(orders):
            text = f"{name}　{jigs}　{KINDS[kind]}"
            box(ax, x + 1.9, 3.35 - 0.75 * n, 3.3, 0.5, text, PAINT[KINDS[kind]])
        ax.text(x, 0.35, note, fontsize=12.5, color=INK)
    save(fig, ROOT / "img/rules.png")


def small_case():
    """手で追える小例の5件と、共有する治具を輪に描く。"""
    fig, ax = canvas(7, 5)
    spots = [
        (3.5 + 1.9 * math.sin(2 * math.pi * n / 5), 2.4 + 1.9 * math.cos(2 * math.pi * n / 5))
        for n in range(5)
    ]
    for n in range(5):
        (x, y), (u, v) = spots[n], spots[(n + 1) % 5]
        ax.plot([x, u], [y, v], color=INK, lw=1.6, zorder=1)
        ax.text(
            3.5 + 1.25 * ((x + u) / 2 - 3.5),
            2.4 + 1.25 * ((y + v) / 2 - 2.4),
            f"治具{n + 1}",
            ha="center",
            va="center",
            fontsize=12,
            color=GOLD,
        )
    for name, (x, y) in zip("ABCDE", spots, strict=True):
        box(ax, x, y, 0.6, 0.5, name, size=14)
    save(fig, ROOT / "img/small_case.png")


def schedule(data, plan):
    """最適解の1例を、横が枠、縦が機械の予定表に描く。

    Parameters
    ----------
    data : Data
        入力。
    plan : pandas.DataFrame
        plans.csv の提案の行。
    """
    fig, ax = canvas(13.4, 0.85 * data.machines + 1.5)
    top, wide, left = 0.85 * data.machines + 0.3, 1.2, 1.1
    for t in range(1, data.slots + 1):
        x = left + wide * (t - 0.5)
        ax.text(x, top + 0.2, slot_name(data, t), ha="center", fontsize=12, color=INK)
    for n in range(1, data.machines + 1):
        ax.text(0.2, top - 0.85 * (n - 0.5), f"機械{n}", va="center", fontsize=12, color=INK)
    for row in plan.itertuples():
        x, y = left + wide * (row.slot - 0.5), top - 0.85 * (row.line - 0.5)
        ax.add_patch(
            Rectangle((x - 0.57, y - 0.39), 1.14, 0.78, fc=PAINT[row.kind], ec="none")
        )
        due = "" if pd.isna(row.due_slot) else f"（{slot_name(data, int(row.due_slot))}まで）"
        ax.text(x, y + 0.17, row.order, ha="center", va="center", fontsize=11.5, color=INK)
        ax.text(
            x, y - 0.05, row.jigs.replace(";", " "), ha="center", va="center", fontsize=9, color=INK
        )
        ax.text(x, y - 0.26, due, ha="center", va="center", fontsize=7.5, color=GOLD)
    for n, kind in enumerate(KINDS):
        ax.add_patch(Rectangle((left + 1.5 * n, top + 0.62), 0.3, 0.25, fc=PAINT[kind], ec="none"))
        ax.text(left + 0.4 + 1.5 * n, top + 0.74, kind, va="center", fontsize=12, color=INK)
    save(fig, ROOT / "output/optimal_plan.png")


def coloring(data, plan):
    """競合グラフを、同じ枠の注文を近くにまとめ、枠ごとの色で描く。

    Parameters
    ----------
    data : Data
        入力。
    plan : pandas.DataFrame
        plans.csv の提案の行。
    """
    fig, ax = canvas(12, 10.4)
    slots = sorted(plan["slot"].unique())
    spots = {}
    for n, t in enumerate(slots):
        angle = 2 * math.pi * n / len(slots)
        cx, cy = 6 + 3.7 * math.sin(angle), 5.2 + 3.7 * math.cos(angle)
        inside = plan[plan["slot"] == t]["order"].tolist()
        for m, i in enumerate(inside):
            turn = 2 * math.pi * m / len(inside)
            spots[i] = (cx + 0.6 * math.sin(turn), cy + 0.6 * math.cos(turn), COLORS[n])
        ax.text(
            6 + 5.2 * math.sin(angle),
            5.2 + 4.85 * math.cos(angle),
            slot_name(data, t),
            ha="center",
            va="center",
            fontsize=14,
            color=INK,
        )
    for a, b in conflicts(data):
        ax.plot(
            [spots[a][0], spots[b][0]], [spots[a][1], spots[b][1]], color="#8a8a8a", lw=0.6, zorder=1
        )
    for i, (x, y, color) in spots.items():
        ax.scatter([x], [y], s=620, color=color, edgecolors="white", linewidths=1.5, zorder=2)
        ax.text(x, y, i, ha="center", va="center", fontsize=9.5, color=INK, zorder=3)
    save(fig, ROOT / "output/conflict_graph.png")


if __name__ == "__main__":
    case = read_data()
    table = pd.read_csv(ROOT / "output/plans.csv", encoding="utf-8-sig")
    chosen = table[table["plan"] == "提案"]
    workflow()
    rules()
    small_case()
    schedule(case, chosen)
    coloring(case, chosen)
