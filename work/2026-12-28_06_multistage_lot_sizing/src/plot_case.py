"""問題設定の説明に使う図を img/ に作る。"""

import matplotlib.pyplot as plt

from . import draw
from .report import COLORS
from .solver import ROOT, read_data

BLUE, GRAY = "#2a78d6", "#c3c9d0"


def parts_tree():
    """部品表を、プレスから組立へ左から右に描く。線の数字は、親1個に使う個数。"""
    data = read_data()
    fig, ax = draw.canvas(12, 5.6)
    places = {"プレス": 1.6, "塗装": 5.6, "組立": 10.2}
    position = {}
    for stage, x in places.items():
        names = [p for p, v in data.items.items() if v.stage == stage]
        for n, p in enumerate(names):
            position[p] = (x, 4.3 - (n + 0.5) * 4.1 / len(names))
        ax.text(x, 4.85, stage, ha="center", fontsize=14, color=COLORS[stage], weight="bold")
    for (p, q), n in data.bom.items():
        (x0, y0), (x1, y1) = position[p], position[q]
        start, end = (x0 + 0.95, y0), (x1 - 0.95, y1)
        draw.arrow(ax, start, end, color="#7b8794", width=1.3)
        # 線が交わる真ん中を避けて、親の側に個数を書く。
        x, y = (start[k] + 0.8 * (end[k] - start[k]) for k in (0, 1))
        white = {"fc": "white", "ec": "none", "pad": 1}
        ax.text(x, y, f"×{n}", fontsize=11, ha="center", va="center", color=draw.INK, bbox=white)
    pale = {"プレス": "#f7ead6", "塗装": "#dff3ea", "組立": "#e2edfb"}
    for p, (x, y) in position.items():
        draw.box(ax, x, y, 1.8, 0.56, p, pale[data.items[p].stage])
    ax.text(
        0.1, 5.3, "スチール家具の部品表：脚は、4つの製品すべてに使う", fontsize=14, color=draw.INK
    )
    draw.save(fig, ROOT / "img/parts_tree.png")


def small_case():
    """1品目の小例で、三つの作り方の、作る量と持ち越す量を比べる。"""
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.7), sharey=True)
    demand, days = (10, 10, 40), (1, 2, 3)
    plans = {
        "毎日作る：300円": (10, 10, 40),
        "まとめて作る：280円": (60, 0, 0),
        "2回に分ける：220円": (20, 0, 40),
    }
    for ax, (title, make) in zip(axes, plans.items(), strict=True):
        left, stock = 0, []
        for n, d in zip(make, demand, strict=True):
            left += n - d
            stock.append(left)
        ax.bar([d - 0.19 for d in days], make, 0.36, color=BLUE, label="作る")
        ax.bar([d + 0.19 for d in days], stock, 0.36, color=GRAY, label="翌日に持ち越す")
        for d, a, b in zip(days, make, stock, strict=True):
            for x, n in ((d - 0.19, a), (d + 0.19, b)):
                if n:
                    ax.text(x, n + 1, n, ha="center", fontsize=11, color=draw.INK)
        ax.set_title(title, loc="left", fontsize=13, color=draw.INK)
        ticks = [f"{d}日目\n出荷{n}" for d, n in zip(days, demand, strict=True)]
        ax.set_xticks(days, ticks, fontsize=11)
        ax.set_ylim(0, 74)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("個")
    axes[2].legend(frameon=False, loc="upper right", fontsize=11)
    fig.tight_layout()
    draw.save(fig, ROOT / "img/small_case.png")


def main():
    """すべての説明図を作る。"""
    parts_tree()
    small_case()


if __name__ == "__main__":
    main()
