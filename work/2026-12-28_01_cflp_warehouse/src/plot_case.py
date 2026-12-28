"""問題設定の説明に使う図を img/ に作る。"""

from . import draw, network
from .report import view
from .solver import ROOT, current_rule, read_data


def workflow():
    """業務の流れを描く。"""
    fig, ax = draw.canvas(13, 2.2)
    texts = [
        "得意先ごとの\n量の見込みを集める",
        "候補地の賃料と\n広さを確かめる",
        "置く倉庫と\n受け持ちを決める",
        "倉庫を契約し\n配送を切り替える",
    ]
    for n, text in enumerate(texts):
        color = draw.PALE if n == 2 else draw.BLUE
        draw.box(ax, 1.5 + 3.3 * n, 1.1, 2.6, 1.2, text, color)
        if n:
            draw.arrow(ax, (3.3 * n - 0.45, 1.1), (3.3 * n + 0.15, 1.1))
    draw.save(fig, ROOT / "img/workflow.png")


def small_case():
    """手で追える小例を描く。4社が一直線に並び、同じ場所が候補地になる。"""
    fig, ax = draw.canvas(9.5, 2.4)
    ax.plot([0.8, 8.8], [1.1, 1.1], color="#9aa5b1", lw=2, zorder=1)
    for name, km in (("A", 0), ("B", 2), ("C", 10), ("D", 12)):
        x = 0.8 + km * 8 / 12
        draw.box(ax, x, 1.1, 0.6, 0.6, name, draw.PALE, 14)
        ax.text(x, 0.4, f"{km} km", ha="center", fontsize=11, color=draw.INK)
        ax.text(x, 1.75, "10トン", ha="center", fontsize=11, color=draw.INK)
    draw.save(fig, ROOT / "img/small_case.png")


def main():
    """すべての説明図を作る。"""
    data = read_data()
    workflow()
    small_case()
    opened, share = current_rule(data)
    network.still([view(data, "今の倉庫", opened, share)], ROOT / "img/current_plan.png")


if __name__ == "__main__":
    main()
