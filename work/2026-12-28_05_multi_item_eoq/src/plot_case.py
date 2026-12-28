"""問題設定の説明に使う図を img/ に作る。"""

import matplotlib.pyplot as plt

from . import draw
from .solver import ROOT, read_data

BLUE, GREEN, RED = "#2a78d6", "#1baf7a", "#b3401a"


def trade_off():
    """段ボール箱・大を例に、間隔と費用の関係を描く。"""
    item = read_data().items["段ボール箱・大"]
    draw.canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    x = [0.8 + n / 50 for n in range(290)]
    ax.plot(x, [item.order / t for t in x], color=BLUE, lw=2)
    ax.plot(x, [item.holding * item.demand * t / 2 for t in x], color=GREEN, lw=2)
    ax.plot(x, [item.cost(t) for t in x], color=draw.INK, lw=2.6)
    best = item.best_cycle()
    ax.plot([best, best], [0, item.cost(best)], color=RED, lw=1.2, ls="--")
    ax.text(best + 0.08, 250, f"{best:.2f}週", color=RED, fontsize=12)
    ax.text(6.65, item.order / 6.6, "発注", color=BLUE, fontsize=12, va="center")
    ax.text(6.65, item.holding * item.demand * 6.6 / 2, "保管", color=GREEN, fontsize=12)
    ax.text(6.65, item.cost(6.6), "合計", color=draw.INK, fontsize=12)
    ax.set(xlim=(0.6, 7.3), ylim=(0, 9000), xlabel="発注の間隔（週）", ylabel="1週間の費用（円）")
    ax.set_title(
        "段ボール箱・大：間隔を延ばすと、発注は減り、保管は増える", loc="left", fontsize=13
    )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    draw.save(fig, ROOT / "img/trade_off.png")


def small_case():
    """小例で、同時に届くときと、1週ずらすときの床面積を比べる。"""
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    weeks = range(1, 5)
    for ax, title, b in (
        (axes[0], "同じ週に届く：最大40 m²", (20, 10, 20, 10)),
        (axes[1], "1週ずらす：最大30 m²", (10, 20, 10, 20)),
    ):
        a = (20, 10, 20, 10)
        ax.bar(weeks, a, 0.7, color=BLUE, edgecolor="white", label="A")
        ax.bar(weeks, b, 0.7, a, color=GREEN, edgecolor="white", label="B")
        ax.axhline(30, color=RED, lw=1.6)
        ax.set_title(title, loc="left", fontsize=13, color=draw.INK)
        ax.set_xticks(weeks, [f"{w}週" for w in weeks])
        ax.spines[["top", "right"]].set_visible(False)
    axes[1].text(4.55, 30.6, "広さ30 m²", color=RED, fontsize=11, ha="right")
    axes[0].set_ylabel("週の初めの床面積（m²）")
    axes[0].set_ylim(0, 46)
    axes[1].legend(frameon=False, ncol=2, loc="upper right")
    fig.tight_layout()
    draw.save(fig, ROOT / "img/small_case.png")


def main():
    """すべての説明図を作る。"""
    trade_off()
    small_case()


if __name__ == "__main__":
    main()
