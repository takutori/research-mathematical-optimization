"""問題設定に載せる、往復と帰り荷の違い、小例の図を作る。答えは描かない。"""

from .draw import GOLD, GREEN, INK, arrow, box, canvas, save
from .solver import ROOT

LOADED, EMPTY = "#2a78d6", "#eb6834"


def return_load(path):
    """荷主ごとに往復する形と、帰りに別の荷主の荷物を積む形を並べる。"""
    fig, ax = canvas(12, 4.4)
    ax.text(
        0.2,
        4.1,
        "帰りの車は、空で走っている（空輸送を減らす便の組み合わせ）",
        fontsize=14,
        color=INK,
    )
    for x, title in (
        (0.2, "今：荷主ごとに、別の車が往復する"),
        (6.4, "帰りに、別の荷主の荷物を積む"),
    ):
        ax.text(x, 3.5, title, fontsize=13, color=GREEN)
    for left in (1.0, 7.2):
        box(ax, left, 2.0, 1.1, 0.8, "港", "#e2f3f0", 13)
        box(ax, left + 3.6, 2.0, 1.1, 0.8, "内陸", "#e2f3f0", 13)
    arrow(ax, (1.6, 2.65), (4.0, 2.65), LOADED, width=3)
    ax.text(2.8, 2.82, "部品A（車1）", ha="center", color=LOADED)
    arrow(ax, (4.0, 2.3), (1.6, 2.3), EMPTY, "--", 2)
    ax.text(2.8, 2.38, "空", ha="center", color=EMPTY)
    arrow(ax, (4.0, 1.7), (1.6, 1.7), LOADED, width=3)
    ax.text(2.8, 1.4, "別の荷主の荷物（車2）", ha="center", color=LOADED)
    arrow(ax, (1.6, 1.15), (4.0, 1.15), EMPTY, "--", 2)
    ax.text(2.8, 0.85, "空", ha="center", color=EMPTY)
    arrow(ax, (7.8, 2.3), (10.2, 2.3), LOADED, width=3)
    ax.text(9.0, 2.45, "部品A（車1）", ha="center", color=LOADED)
    arrow(ax, (10.2, 1.7), (7.8, 1.7), LOADED, width=3)
    ax.text(9.0, 1.4, "別の荷主の荷物（同じ車1）", ha="center", color=LOADED)
    ax.text(
        0.2,
        0.2,
        "ちょうど逆向きの荷物がなくても、3社以上をつないで輪にできることがある。",
        color=INK,
    )
    save(fig, path)


def small_case(path):
    """小例の3地点と三つの便を描く。"""
    fig, ax = canvas(8, 5)
    ax.text(0.1, 4.7, "手で追える小例（空輸送を減らす便の組み合わせ）", fontsize=14, color=INK)
    spots = {"A": (4.0, 3.9), "B": (6.6, 1.0), "C": (1.4, 1.0)}
    for a, b in (("A", "B"), ("B", "C"), ("C", "A")):
        (x1, y1), (x2, y2) = spots[a], spots[b]
        ends = [(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t) for t in (0.17, 0.83)]
        arrow(ax, *ends, LOADED, width=3)
    for text, x, y in (("便1", 5.75, 2.65), ("便2", 4.0, 0.7), ("便3", 2.25, 2.65)):
        ax.text(x, y, text, ha="center", color=GOLD, fontsize=13)
    for name, (x, y) in spots.items():
        box(ax, x, y, 0.8, 0.65, name, "#eaf0f8", 14)
    save(fig, path)


if __name__ == "__main__":
    return_load(ROOT / "img/return_load.png")
    small_case(ROOT / "img/small_case.png")
