"""問題設定と数式に載せる、荷物の一覧・小例・離れ方の図を作る。答えは描かない。"""

import matplotlib.pyplot as plt

from .draw import GOLD, GREEN, INK, canvas, save
from .solver import ROOT, read_data


def piece(ax, x, y, width, height, text, color):
    """長方形と、中央の文字を描く。"""
    ax.add_patch(plt.Rectangle((x, y), width, height, fc=color, ec="white", lw=2, zorder=2))
    middle = {"ha": "center", "va": "center", "color": INK, "zorder": 3}
    ax.text(x + width / 2, y + height / 2, text, fontsize=11, **middle)


def cargo(path):
    """基本条件の荷台と荷物を、同じ縮尺で並べる。"""
    data = read_data()
    fig, ax = canvas(14, 7.4)
    title = "荷台と10個の荷物（同じ縮尺、上から見た図）。重ならないように全部置けるか"
    ax.text(0.1, 7.1, title, fontsize=14, color=INK)
    scale = 1 / 72
    width, depth = data.bed
    ax.add_patch(
        plt.Rectangle((0.2, 3.3), depth * scale, width * scale, fc="#f7f8f9", ec=INK, lw=2)
    )
    ax.text(0.35, 6.3, f"荷台：幅{width}cm × 奥行き{depth}cm", color=INK, fontsize=12)
    ax.text(0.35, 3.45, "前（運転席の側）", color=INK, fontsize=11)
    ax.text(8.7, 3.45, "後ろの扉", ha="right", color=INK, fontsize=11)
    spots = [(9.3, 4.3), (11.8, 4.7), (0.2, 1.1), (2.0, 1.1), (4.5, 1.1)]
    spots += [(6.1, 1.1), (8.1, 1.1), (8.1, 2.3), (10.75, 1.1), (12.15, 1.1)]
    for box, (x, y) in zip(data.boxes, spots, strict=True):
        w, h = box.size
        color = "#b9d6f7" if box.turn else "#d5d9dd"
        text = f"{box.name}\n{w}×{h}" if min(w, h) > 45 else f"{box.name} {w}×{h}"
        piece(ax, x, y, h * scale, w * scale, text, color)
    note = "数字は、幅×奥行き（cm）。青は90度回してよい荷物、灰色は回せない荷物。"
    ax.text(0.2, 0.55, note, color=GREEN)
    ax.text(0.2, 0.15, f"荷物と荷物の間は、{data.gap}cm以上空ける。", color=GREEN)
    save(fig, path)


def small_case(path):
    """面積では足りるのに載らない小例を、荷物だけ並べて示す。"""
    fig, ax = canvas(12, 4.6)
    ax.text(0.1, 4.3, "手で追える小例：幅237cmの荷台に、3つの荷物を置く", fontsize=14, color=INK)
    scale = 1 / 82
    piece(ax, 0.3, 1.6, 130 * scale, 130 * scale, "木箱1\n130×130", "#b9d6f7")
    piece(ax, 2.2, 1.6, 130 * scale, 130 * scale, "木箱2\n130×130", "#b9d6f7")
    piece(ax, 4.1, 1.6, 60 * scale, 100 * scale, "台\n100\n×60", "#b9d6f7")
    size = (200 * scale, 237 * scale)
    ax.add_patch(plt.Rectangle((6.2, 0.95), *size, fc="#f7f8f9", ec=INK, lw=2))
    ax.text(6.35, 2.3, "荷台\n幅237cm\n奥行き200cm", va="center", color=INK, fontsize=11.5)
    note = "面積の合計は 39,800cm²。\n荷台の面積は 47,400cm²。\n面積は足りている。\nでは、載るか？"
    ax.text(9.1, 2.4, note, va="center", color=GOLD, fontsize=12.5)
    ax.text(0.1, 0.3, "隙間は0cm、どの荷物も90度回してよいとする。", color=GREEN)
    save(fig, path)


def four_ways(path):
    """2つの荷物が重ならないときの、4つの離れ方を並べる。"""
    fig, ax = canvas(13, 4.3)
    title = "2つの荷物が重ならない ⇔ 左・右・前・後ろの、どれかに離れている"
    ax.text(0.1, 4.0, title, fontsize=14, color=INK)
    ways = (
        ("iはjの左", "$a_{ij}=1$", (0.1, 1.0), (1.4, 1.5)),
        ("iはjの右", "$a_{ji}=1$", (1.6, 1.5), (0.1, 1.0)),
        ("iはjの前", "$b_{ij}=1$", (0.3, 2.1), (0.8, 0.8)),
        ("iはjの後ろ", "$b_{ji}=1$", (0.8, 0.8), (0.3, 1.9)),
    )
    for k, (name, symbol, first, second) in enumerate(ways):
        x = 0.2 + 3.2 * k
        ax.add_patch(plt.Rectangle((x, 0.7), 2.8, 2.5, fc="#f7f8f9", ec="#c4cad0", lw=1.4))
        piece(ax, x + first[0], first[1], 1.1, 0.9, "i", "#b9d6f7")
        piece(ax, x + second[0], second[1], 1.2, 1.05, "j", "#f9c9ab")
        ax.text(x + 1.4, 3.4, f"{name}　{symbol}", ha="center", color=INK, fontsize=12)
    ax.text(0.1, 0.25, "上から見た図。右がX（左から右）、下がY（前から後ろ）の向き。", color=GREEN)
    save(fig, path)


if __name__ == "__main__":
    cargo(ROOT / "img/cargo.png")
    small_case(ROOT / "img/small_case.png")
    four_ways(ROOT / "img/four_ways.png")
