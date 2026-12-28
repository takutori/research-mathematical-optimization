"""問題設定の説明に使う図を img/ に作る。"""

from . import draw, network
from .report import view
from .solver import ROOT, current_rule, read_data


def workflow():
    """業務の流れを描く。"""
    fig, ax = draw.canvas(13, 2.2)
    texts = [
        "営業所の間の\n荷物量を集める",
        "ハブにできる場所と\n能力を確かめる",
        "ハブの場所と\n使い分けを決める",
        "仕分けの区分と\n便を組み替える",
    ]
    for n, text in enumerate(texts):
        color = draw.PALE if n == 2 else draw.BLUE
        draw.box(ax, 1.5 + 3.3 * n, 1.1, 2.6, 1.2, text, color)
        if n:
            draw.arrow(ax, (3.3 * n - 0.45, 1.1), (3.3 * n + 0.15, 1.1))
    draw.save(fig, ROOT / "img/workflow.png")


def small_case():
    """手で追える小例を描く。ハブBとC、その中間の営業所E。"""
    fig, ax = draw.canvas(9.5, 2.4)
    ax.plot([0.8, 8.8], [1.1, 1.1], color="#9aa5b1", lw=2, zorder=1)
    for name, km in (("A", 0), ("B", 2), ("E", 6), ("C", 10), ("D", 12)):
        x = 0.8 + km * 8 / 12
        hub = name in "BC"
        draw.box(ax, x, 1.1, 0.6, 0.6, name, "#f7c59b" if hub else draw.PALE, 14)
        ax.text(x, 0.4, f"{km} km", ha="center", fontsize=11, color=draw.INK)
        if hub:
            ax.text(x, 1.75, "ハブ", ha="center", fontsize=11, color=draw.GOLD)
    draw.save(fig, ROOT / "img/small_case.png")


def main():
    """すべての説明図を作る。"""
    data = read_data()
    workflow()
    small_case()
    now = view(data, "今のハブ", *current_rule(data))
    network.still([now], ROOT / "img/current_plan.png", 9, 6.4)


if __name__ == "__main__":
    main()
