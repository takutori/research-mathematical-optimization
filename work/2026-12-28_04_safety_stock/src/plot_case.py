"""問題設定の説明に使う図を img/ に作る。"""

import math

import matplotlib.pyplot as plt

from . import draw
from .solver import ROOT, read_data

GREEN, RED = "#1baf7a", "#b3401a"


def flow():
    """工程の並びと、お客さんへの流れを描く。"""
    data = read_data()
    fig, ax = draw.canvas(15, 2.6)
    names = [*reversed(data.stages), "お客さん"]
    for n, name in enumerate(names):
        x = 1.2 + 2.1 * n
        usable = n < len(data.stages) and data.stages[name].allowed
        draw.box(ax, x, 1.6, 1.6, 0.8, name, draw.PALE if usable else "#f1f1f1")
        if n:
            draw.arrow(ax, (x - 1.3, 1.6), (x - 0.8, 1.6))
        if n < len(data.stages):
            days = [data.days[p, name] for p in data.products]
            text = f"{min(days)}〜{max(days)}日" if min(days) < max(days) else f"{days[0]}日"
            ax.text(x, 0.8, text, ha="center", fontsize=12, color=draw.INK)
            if not usable:
                ax.text(x, 0.35, "錆びるので置けない", ha="center", fontsize=10, color=RED)
        else:
            ax.text(x, 0.8, "納期 2〜10日", ha="center", fontsize=12, color=draw.INK)
    draw.save(fig, ROOT / "img/flow.png")


def square_root():
    """備える日数と、持つ個数の関係を描く。"""
    draw.canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(8, 4.2))
    x = [n / 10 for n in range(161)]
    ax.plot(x, [10 * math.sqrt(v) for v in x], color=GREEN, lw=2.6)
    ax.plot([0, 16], [0, 40], color="#9aa5b1", lw=1.6, ls="--")
    for days in (1, 4, 9, 16):
        pieces = 10 * math.sqrt(days)
        ax.scatter([days], [pieces], color=GREEN, s=50, zorder=3)
        ax.annotate(
            f"{days}日 → {pieces:.0f}個",
            (days, pieces),
            (6, -16),
            textcoords="offset points",
            ha="left",
            fontsize=11,
        )
    ax.text(10.4, 21.5, "0日と16日だけを混ぜた直線", color="#6b7682", fontsize=11)
    ax.set(xlim=(0, 18), ylim=(0, 48), xlabel="備える日数", ylabel="余分に持つ個数")
    ax.set_title("4倍の日数に備えても、余分は2倍で足りる", loc="left", fontsize=13)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    draw.save(fig, ROOT / "img/square_root.png")


def small_case():
    """小例の4つの持ち方を描く。"""
    fig, ax = draw.canvas(12.5, 5.6)
    plans = [
        ("どの工程も、自分の3日に備える", (3, 3, 3)),
        ("製品だけで、9日に備える", (0, 0, 9)),
        ("部品で6日、製品で3日", (0, 6, 3)),
        ("原料で3日、製品で6日", (3, 0, 6)),
    ]
    price = (1, 2, 5)
    for n, name in enumerate(("原料（1円）", "部品（2円）", "製品（5円）")):
        ax.text(5.6 + 2 * n, 5.2, name, ha="center", fontsize=12, color=draw.INK)
    for row, (name, cover) in enumerate(plans):
        y = 4.3 - 1.15 * row
        best = row == 2
        if best:
            ax.axhspan(y - 0.52, y + 0.52, color="#eef6f2", zorder=0)
        ax.text(0.2, y, name, va="center", fontsize=12, color=draw.INK)
        ax.plot([5, 10.3], [y, y], color="#9aa5b1", lw=1.4, zorder=1)
        for n, days in enumerate(cover):
            color = GREEN if days else "#ffffff"
            edge = GREEN if days else "#9aa5b1"
            size = 260 + 110 * days if days else 60
            ax.scatter(5.6 + 2 * n, y, s=size, color=color, edgecolor=edge, zorder=2)
            if days:
                ax.text(
                    5.6 + 2 * n, y, f"{days}日", ha="center", va="center", fontsize=11, zorder=3
                )
        cost = sum(p * math.sqrt(d) for p, d in zip(price, cover, strict=True))
        weight = "bold" if best else "normal"
        ax.text(10.6, y, f"{cost:.2f}円", va="center", fontsize=13, weight=weight, color=draw.INK)
    draw.save(fig, ROOT / "img/small_case.png")


def main():
    """すべての説明図を作る。"""
    flow()
    square_root()
    small_case()


if __name__ == "__main__":
    main()
