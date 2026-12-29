"""問題設定に載せる、積荷の変化と小例の図を作る。答えは描かない。"""

from matplotlib.patches import Rectangle

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT


def one_truck(path):
    """1台が積み降ろしを繰り返す間の、積荷の変化を描く。"""
    fig, ax = canvas(12.5, 5)
    ax.text(
        0.2, 4.7, "積み降ろしを繰り返すトラックの荷台（工場間の部品輸送）", fontsize=14, color=INK
    )
    stops = (("鋳造工場", "Aを5枚積む\nBを3枚積む"), ("加工工場", "Aを降ろす"))
    stops += (("塗装工場", "Bを降ろす\nDを6枚積む"), ("組立工場", "Dを降ろす"))
    spots = (1.6, 4.7, 7.8, 10.9)
    for x, (name, work) in zip(spots, stops, strict=True):
        box(ax, x, 2.9, 1.9, 0.6, name, BLUE, 12)
        ax.text(x, 2.45, work, ha="center", va="top", color=GREEN, fontsize=11)
    loads = ((("#8fbdf0", 5), ("#f0b48f", 3)), (("#f0b48f", 3),), (("#9fd3b8", 6),))
    for a, b, parts in zip(spots, spots[1:], loads, strict=False):
        arrow(ax, (a + 1.0, 2.9), (b - 1.0, 2.9), INK)
        left = (a + b) / 2 - 1.05
        ax.add_patch(Rectangle((left, 3.35), 2.1, 0.5, fc="none", ec=INK, lw=1.4))
        for color, count in parts:
            for _ in range(count):
                ax.add_patch(Rectangle((left + 0.03, 3.4), 0.21, 0.4, fc=color, ec="white"))
                left += 0.256
        total = sum(count for _, count in parts)
        ax.text((a + b) / 2, 3.98, f"{total}枚", ha="center", color=GOLD, fontsize=12)
    text = "荷台の枠は8枚分。運ぶ荷物は合わせて14枚だが、同時に積むのは8枚まで。"
    ax.text(0.2, 0.75, text, color=INK, fontsize=12)
    ax.text(0.2, 0.25, "四角1つがパレット1枚。Aが青、Bが橙、Dが緑。", color=INK, fontsize=11)
    save(fig, path)


def small_case(path):
    """小例の3つの荷物と、移動時間を描く。"""
    fig, ax = canvas(12, 5.4)
    title = "手で追える小例（部品の輸送）　積載量10枚"
    ax.text(0.2, 5.1, title, fontsize=14, color=INK)
    spots = {"甲": (1.6, 2.6), "乙": (6.0, 2.6), "丙": (10.4, 2.6), "車庫": (6.0, 0.9)}
    for a, b, text, spot in (
        ("甲", "乙", "20分", (3.8, 2.3)),
        ("乙", "丙", "20分", (8.2, 2.3)),
        ("車庫", "甲", "20分", (3.5, 1.5)),
        ("車庫", "乙", "25分", (6.4, 1.6)),
        ("車庫", "丙", "20分", (8.5, 1.5)),
    ):
        ax.plot(*zip(spots[a], spots[b], strict=True), color="#c3cad2", lw=2, zorder=0)
        ax.text(*spot, text, ha="center", color=GOLD, fontsize=12)
    for name, (x, y) in spots.items():
        box(ax, x, y, 1.3, 0.6, name, PALE if name == "車庫" else BLUE, 13)
    for a, b, height, text in (
        (1.6, 10.4, 4.4, "荷物A　6枚"),
        (1.8, 5.8, 3.6, "荷物B　4枚"),
        (6.2, 10.2, 3.6, "荷物C　4枚"),
    ):
        arrow(ax, (a, height), (b, height), GREEN)
        ax.text((a + b) / 2, height + 0.12, text, ha="center", color=GREEN, fontsize=12)
    ax.text(0.2, 0.15, "甲と丙の間は40分。納期の心配はない。", color=INK)
    save(fig, path)


if __name__ == "__main__":
    one_truck(ROOT / "img/one_truck.png")
    small_case(ROOT / "img/small_case.png")
