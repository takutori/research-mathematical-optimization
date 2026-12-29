"""問題設定に載せる、分けて運ぶ場面と小例の図を作る。答えは描かない。"""

from matplotlib.patches import Rectangle

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT


def square(x, y, width, height, face, edge):
    """枠付きの四角を作る。"""
    return Rectangle((x, y), width, height, fc=face, ec=edge, lw=1.4)


def big_order(path):
    """積載量を超える注文を、満載の1台と、端数に分けて運ぶ様子を描く。"""
    fig, ax = canvas(12, 4.6)
    ax.text(
        0.2, 4.3, "14枚の注文を、10枚積みのトラックで運ぶ（建材の配送）", fontsize=14, color=INK
    )

    def truck(y, loads, name):
        ax.text(0.3, y, name, va="center", color=INK, fontsize=12)
        ax.add_patch(square(2.2, y - 0.4, 6.0, 0.8, "none", INK))
        left = 0
        for count, color in loads:
            for _ in range(count):
                ax.add_patch(square(2.25 + 0.595 * left, y - 0.33, 0.54, 0.66, color, "white"))
                left += 1

    truck(3.3, [(10, "#8fbdf0")], "1台目（満載）")
    truck(1.9, [(4, "#8fbdf0")], "2台目（端数）")
    ax.text(4.8, 1.9, "空き6枚。別の荷物を積める", va="center", color=GOLD, fontsize=12)
    arrow(ax, (8.5, 3.3), (9.6, 2.85), INK)
    arrow(ax, (8.5, 1.9), (9.6, 2.35), INK)
    box(ax, 10.7, 2.6, 2.0, 1.2, "湾岸マンション\n14枚の注文\n荷受けは2回", BLUE, 11)
    text = "四角1つがパレット1枚。荷受けのたびに、フォークリフトと人を手配する費用がかかる。"
    ax.text(0.2, 0.5, text, color=GREEN)
    save(fig, path)


def small_case(path):
    """小例の3件の位置、移動時間、枚数を描く。"""
    fig, ax = canvas(11, 5.2)
    title = "手で追える小例（建材の配送）　積載量10枚"
    ax.text(0.2, 4.9, title, fontsize=14, color=INK)
    spots = {"C": (5.5, 3.9), "A": (1.6, 2.6), "B": (9.4, 2.6), "倉庫": (5.5, 1.3)}
    for a, b, text, spot in (
        ("倉庫", "A", "20分", (3.4, 1.55)),
        ("倉庫", "B", "20分", (7.6, 1.55)),
        ("倉庫", "C", "20分", (5.9, 2.6)),
        ("A", "C", "15分", (3.4, 3.55)),
        ("B", "C", "15分", (7.6, 3.55)),
    ):
        arrow(ax, spots[a], spots[b], "#aab4bf", width=1.4)
        arrow(ax, spots[b], spots[a], "#aab4bf", width=1.4)
        ax.text(*spot, text, ha="center", color=GOLD, fontsize=12)
    for name, (x, y) in spots.items():
        text = "資材センター" if name == "倉庫" else f"{name}　6枚\n荷受けは2回まで"
        box(ax, x, y, 2.3, 0.85, text, PALE if name == "倉庫" else BLUE, 11)
    ax.text(0.2, 0.2, "AとBの間は30分。1回に降ろすのは、2枚以上。", color=GREEN)
    save(fig, path)


if __name__ == "__main__":
    big_order(ROOT / "img/big_order.png")
    small_case(ROOT / "img/small_case.png")
