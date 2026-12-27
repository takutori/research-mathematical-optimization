"""問題文に載せる、拠点の地図、行き先表と回り方の説明、業務の流れの図を作る。"""

import pandas as pd

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT, read_data

PLACE = {
    "仙台": (12.0, 5.2),
    "新潟": (8.6, 5.4),
    "東京": (11.2, 2.4),
    "名古屋": (8.4, 1.5),
    "大阪": (5.6, 2.6),
    "広島": (3.2, 1.2),
    "福岡": (0.9, 2.6),
}


def network(data, path, trucks=None):
    """拠点と、使える区間または台数を描く。

    Parameters
    ----------
    data : Data
        入力。
    path : pathlib.Path
        保存先。
    trucks : dict, optional
        区間から台数への対応。渡すと、台数のある区間だけを向き付きで描く。
    """
    fig, ax = canvas(13, 6.2)
    for i, j in trucks or data.lanes:
        (x, y), (u, v) = PLACE[i], PLACE[j]
        if trucks is None:
            ax.plot([x, u], [y, v], color=INK, lw=1.4, alpha=0.35, zorder=1)
            continue
        dx, dy = u - x, v - y
        size = (dx**2 + dy**2) ** 0.5
        # 往復の2本が重ならないように、進む向きの左へずらす。
        x, y = x - 0.13 * dy / size, y + 0.13 * dx / size
        u, v = x + dx, y + dy
        # 箱の縁で線を切る。
        cut = min(0.72 / max(abs(dx), 1e-9), 0.42 / max(abs(dy), 1e-9))
        width = 0.8 + 0.45 * trucks[i, j]
        arrow(ax, (x + dx * cut, y + dy * cut), (u - dx * cut, v - dy * cut), width=width)
        ax.text(
            x + 0.4 * dx,
            y + 0.4 * dy,
            trucks[i, j],
            ha="center",
            va="center",
            fontsize=11,
            color=GOLD,
            bbox={"fc": "white", "ec": "none", "pad": 1},
            zorder=2,
        )
    for name, (x, y) in PLACE.items():
        box(ax, x, y, 1.15, 0.5, name, PALE if name in data.hub.values() else BLUE)
    note = "緑は、現行ルールの中継拠点。" + (
        "線は、一晩で走れる区間" if trucks is None else "数字は、一晩の台数"
    )
    ax.text(0.3, 5.7, note, fontsize=13, color=GREEN)
    save(fig, path)


def rules():
    """行き先表の決まりと、行きと帰りの台数の決まりを描く。"""
    fig, ax = canvas(13, 5.2)
    ax.text(0.3, 4.8, "東京に着いた福岡行きは、どこから来ても同じ便に積む", fontsize=12.5, color=GREEN)
    box(ax, 1.0, 3.6, 1.1, 0.55, "仙台")
    box(ax, 1.0, 1.4, 1.1, 0.55, "新潟")
    box(ax, 3.2, 2.5, 1.1, 0.55, "東京", PALE)
    box(ax, 5.4, 3.6, 1.1, 0.55, "大阪")
    box(ax, 5.4, 1.4, 1.1, 0.55, "名古屋")
    arrow(ax, (1.6, 3.4), (2.6, 2.75))
    arrow(ax, (1.6, 1.6), (2.6, 2.25))
    arrow(ax, (3.8, 2.75), (4.8, 3.4), width=3.4)
    arrow(ax, (3.8, 2.25), (4.8, 1.6), color=GOLD, style=":")
    ax.text(4.0, 3.45, "全部", fontsize=12, color=INK, ha="center")
    ax.text(4.15, 1.45, "分けない", fontsize=12, color=GOLD, ha="center")
    ax.text(7.0, 4.8, "どの拠点でも、出る台数と着く台数をそろえる", fontsize=12.5, color=GREEN)
    box(ax, 8.0, 3.6, 1.1, 0.55, "甲")
    box(ax, 12.0, 3.6, 1.1, 0.55, "乙")
    box(ax, 10.0, 1.2, 1.1, 0.55, "丙")
    arrow(ax, (11.4, 3.6), (8.6, 3.6))
    arrow(ax, (8.35, 3.2), (9.65, 1.55))
    arrow(ax, (10.35, 1.55), (11.65, 3.2))
    ax.text(10.0, 3.8, "1台", fontsize=12, color=GOLD, ha="center")
    ax.text(8.55, 2.2, "1台", fontsize=12, color=GOLD, ha="center")
    ax.text(11.5, 2.2, "1台", fontsize=12, color=GOLD, ha="center")
    save(fig, ROOT / "img/rules.png")


def workflow():
    """夜ごとの業務の流れを描く。"""
    fig, ax = canvas(13, 2.4)
    steps = ["前日\n翌日の荷物を見積もる", "台数と積み替えの\n能力を確かめる", "行き先表と\n台数を決める", "担当者が確かめて\n各拠点へ配る"]
    for n, text in enumerate(steps):
        x = 1.6 + 3.25 * n
        box(ax, x, 1.2, 2.5, 1.2, text, PALE if n == 2 else BLUE)
        if n < 3:
            arrow(ax, (x + 1.3, 1.2), (x + 1.92, 1.2))
    save(fig, ROOT / "img/workflow.png")


if __name__ == "__main__":
    case = read_data()
    network(case, ROOT / "img/network.png")
    plan = pd.read_csv(ROOT / "output/trucks.csv", encoding="utf-8-sig")
    plan = plan[plan["plan"] == "提案"]
    count = dict(zip(zip(plan["origin"], plan["destination"], strict=True), plan["trucks"], strict=True))
    network(case, ROOT / "output/optimal_plan.png", count)
    rules()
    workflow()
