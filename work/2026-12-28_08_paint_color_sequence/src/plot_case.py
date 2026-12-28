"""問題設定に載せる、洗浄の向きと小例の図を作る。答えは描かない。"""

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT


def direction(path):
    """薄い色から濃い色へは短く、逆は長いことを示す。"""
    fig, ax = canvas(11, 3.4)
    ax.text(
        0.2, 3.1, "同じ2色でも、順番で洗浄の時間が違う（塗装の色の順番）", fontsize=14, color=INK
    )
    for x, first, second, minutes, note, color in (
        (0.3, "白", "赤", "10分", "白が少し残っても、赤では目立たない", GREEN),
        (5.8, "赤", "白", "塗れない", "赤が少しでも残ると、白がピンクになる", GOLD),
    ):
        for dx, name in ((0.7, first), (4.2, second)):
            fill = "#f2f2f2" if name == "白" else "#e08a78"
            box(ax, x + dx, 1.8, 1.2, 0.9, name, fill, 14)
        arrow(ax, (x + 1.4, 1.8), (x + 3.5, 1.8), color, width=2.4)
        ax.text(x + 2.45, 2.05, minutes, ha="center", fontsize=13, color=color)
        ax.text(x + 2.45, 0.7, note, ha="center", fontsize=11.5, color=INK)
    save(fig, path)


def small_case(path):
    """小例の、洗浄時間の表を描く。"""
    fig, ax = canvas(10, 4.6)
    ax.text(0.2, 4.3, "手で追える小例：洗浄の時間（分）　塗装の色の順番", fontsize=14, color=INK)
    names = ("白", "黄", "赤", "紺")
    rows = {
        "前日の黒": (30, 20, 8, 5),
        "白": (None, 5, 6, 7),
        "黄": (12, None, 5, 6),
        "赤": (15, 14, None, 5),
        "紺": (30, 20, 12, None),
    }
    for k, name in enumerate(names):
        box(ax, 3.4 + 1.6 * k, 3.55, 1.4, 0.45, f"次が{name}", PALE, 12)
    for r, (name, values) in enumerate(rows.items()):
        y = 2.95 - 0.58 * r
        box(ax, 1.4, y, 2.0, 0.42, f"前が{name.removeprefix('前が')}", PALE, 12)
        for k, value in enumerate(values):
            text = "" if value is None else str(value)
            box(ax, 3.4 + 1.6 * k, y, 1.4, 0.42, text, "#f3f4f6" if value is None else BLUE, 13)
    save(fig, path)


if __name__ == "__main__":
    direction(ROOT / "img/direction.png")
    small_case(ROOT / "img/small_case.png")
