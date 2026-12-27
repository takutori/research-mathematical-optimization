"""問題文に載せる、分担の全体像と工場の時間の使い方の図を作る。"""

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT, read_data


def overview(data):
    """工場が作れる製品と、送り先の地域を描く。

    Parameters
    ----------
    data : Data
        入力。
    """
    fig, ax = canvas(13, 6.4)
    ax.text(3.1, 6.05, "工場と、作れる製品", ha="center", fontsize=13, color=GREEN)
    ax.text(11.2, 6.05, "送り先", ha="center", fontsize=13, color=GREEN)
    ax.text(7.9, 6.05, "どの組も送れる。運賃は距離で変わる", ha="center", fontsize=12, color=GOLD)
    rights = {i: 5.4 - 0.8 * n for n, i in enumerate(data.regions)}
    for n, j in enumerate(data.capacity):
        y = 5.0 - 1.35 * n
        names = [k for p, k in data.lines if p == j]
        text = f"{j}\n{'・'.join(names[:3])}\n{'・'.join(names[3:])}"
        box(ax, 3.1, y, 5, 1.05, text, PALE, 11)
        for v in rights.values():
            ax.plot([5.7, 10.1], [y, v], color=INK, lw=0.8, alpha=0.3, zorder=1)
    for i, y in rights.items():
        box(ax, 11.2, y, 2, 0.55, i)
    save(fig, ROOT / "img/overview.png")


def sharing():
    """1か月の工場の時間を、製品の生産と切替がどう分け合うかを描く。"""
    fig, ax = canvas(13, 3.6)
    for y, parts, note in (
        (2.6, [("緑茶", 3.7), ("水", 2.1), ("麦茶", 2.0)], "3製品。切替が3回"),
        (1.0, [("緑茶", 2.8), ("水", 1.6), ("麦茶", 1.4), ("コーヒー", 1.4)], "4製品。切替が4回になり、\n作れる量が減る"),
    ):
        left = 0.3
        for name, width in parts:
            box(ax, left + 0.3, y, 0.5, 0.8, "切替", "#f6e3d8", 9)
            box(ax, left + 0.6 + width / 2, y, width - 0.1, 0.8, name, PALE)
            left += 0.6 + width
        ax.text(10.3, y, note, va="center", fontsize=12, color=INK)
    ax.text(0.3, 3.3, "一つの工場の1か月。横の長さが時間で、合計に上限がある", fontsize=12.5, color=GREEN)
    save(fig, ROOT / "img/sharing.png")


def workflow():
    """毎月の業務の流れを描く。"""
    fig, ax = canvas(13, 2.4)
    steps = ["月の半ば\n翌月の需要が決まる", "工場の時間を\n確かめる", "作る工場と\n送り先を分担する", "担当者が確かめて\n各工場へ指示する"]
    for n, text in enumerate(steps):
        x = 1.6 + 3.25 * n
        box(ax, x, 1.2, 2.5, 1.2, text, PALE if n == 2 else BLUE)
        if n < 3:
            arrow(ax, (x + 1.3, 1.2), (x + 1.92, 1.2))
    save(fig, ROOT / "img/workflow.png")


if __name__ == "__main__":
    overview(read_data())
    sharing()
    workflow()
