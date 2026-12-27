"""問題文に載せる、拠点の地図、混載の効果、業務の流れの図を作る。"""

import pandas as pd

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT, read_data

PLACE = {
    "仙台": (9.8, 5.9),
    "埼玉": (9.0, 4.1),
    "栃木工場": (12.2, 4.6),
    "静岡工場": (10.8, 1.0),
    "名古屋": (7.0, 1.9),
    "大阪": (5.0, 3.6),
    "岡山工場": (4.2, 0.5),
    "広島": (2.4, 2.2),
    "福岡": (0.8, 0.9),
}


def network(data, path, trips=None):
    """拠点と、使える区間または便数を描く。

    Parameters
    ----------
    data : Data
        入力。
    path : pathlib.Path
        保存先。
    trips : dict, optional
        区間から便数への対応。渡すと、便のある区間だけを向き付きで描く。
    """
    fig, ax = canvas(13, 6.4)
    for i, j in trips or data.lanes:
        (x, y), (u, v) = PLACE[i], PLACE[j]
        if trips is None:
            ax.plot([x, u], [y, v], color=INK, lw=1.4, alpha=0.35, zorder=1)
            continue
        dx, dy = u - x, v - y
        size = (dx**2 + dy**2) ** 0.5
        # 往復の2本が重ならないように、進む向きの左へずらす。
        x, y = x - 0.1 * dy / size, y + 0.1 * dx / size
        u, v = x + dx, y + dy
        # 箱の縁で線を切る。
        cut = min(0.68 / max(abs(dx), 1e-9), 0.36 / max(abs(dy), 1e-9))
        arrow(ax, (x + dx * cut, y + dy * cut), (u - dx * cut, v - dy * cut), width=0.8 + 0.6 * trips[i, j])
        ax.text(
            x + 0.42 * dx,
            y + 0.42 * dy,
            trips[i, j],
            ha="center",
            va="center",
            fontsize=11,
            color=GOLD,
            bbox={"fc": "white", "ec": "none", "pad": 1},
            zorder=2,
        )
    for name, (x, y) in PLACE.items():
        box(ax, x, y, 1.15, 0.5, name, PALE if name in data.plants else BLUE)
    note = "緑は工場、青は倉庫。" + (
        "線は、1日で走れる区間" if trips is None else "数字は、1週間の便数"
    )
    ax.text(0.3, 5.9, note, fontsize=13, color=GREEN)
    save(fig, path)


def pooling():
    """別々に直行する場合と、途中の倉庫まで混載する場合を比べる。"""
    fig, ax = canvas(13, 4.4)
    for left, title in ((0, "別々に送る: 2便。どちらも半分空き"), (6.6, "途中まで混ぜる: 長い区間は1便で済む")):
        ax.text(left + 0.3, 4.0, title, fontsize=13, color=GREEN)
        box(ax, left + 0.9, 2, 1.1, 0.6, "工場", PALE)
        box(ax, left + 5.4, 3.1, 1.1, 0.6, "倉庫A")
        box(ax, left + 5.4, 0.9, 1.1, 0.6, "倉庫B")
    arrow(ax, (1.5, 2.15), (4.8, 3.05))
    arrow(ax, (1.5, 1.85), (4.8, 0.95))
    ax.text(2.9, 2.95, "8枚", fontsize=12, color=GOLD)
    ax.text(2.9, 0.95, "8枚", fontsize=12, color=GOLD)
    arrow(ax, (8.1, 2.1), (11.4, 3.0), width=3.2)
    arrow(ax, (12, 2.75), (12, 1.25))
    ax.text(9.0, 2.95, "8枚＋8枚＝16枚", fontsize=12, color=GOLD)
    ax.text(12.15, 1.95, "8枚", fontsize=12, color=GOLD)
    save(fig, ROOT / "img/pooling.png")


def workflow():
    """毎月の業務の流れを描く。"""
    fig, ax = canvas(13, 2.4)
    steps = ["月の半ば\n翌月の量が決まる", "便と着車の上限を\n確かめる", "区間と便数、\n荷物の経路を決める", "担当者が確かめて\n運送会社に頼む"]
    for n, text in enumerate(steps):
        x = 1.6 + 3.25 * n
        box(ax, x, 1.2, 2.5, 1.2, text, PALE if n == 2 else BLUE)
        if n < 3:
            arrow(ax, (x + 1.3, 1.2), (x + 1.92, 1.2))
    save(fig, ROOT / "img/workflow.png")


if __name__ == "__main__":
    case = read_data()
    network(case, ROOT / "img/network.png")
    plan = pd.read_csv(ROOT / "output/plans.csv", encoding="utf-8-sig")
    plan = plan[plan["plan"] == "提案"]
    trips = dict(zip(zip(plan["origin"], plan["destination"], strict=True), plan["trips"], strict=True))
    network(case, ROOT / "output/optimal_plan.png", trips)
    pooling()
    workflow()
