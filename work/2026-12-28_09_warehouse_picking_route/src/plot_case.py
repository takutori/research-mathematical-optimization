"""問題設定に載せる、倉庫のグラフと小例の図を作る。答えは描かない。"""

import matplotlib.pyplot as plt

from .draw import GOLD, GREEN, INK, box, canvas, save
from .solver import ROOT


def shelves(ax, x0, y0, aisles, bays, gap, step, picks, blocked=()):
    """通路と棚を描き、集める品と通れない所に印を付ける。角の位置を返す。"""
    top = y0 + (bays + 0.8) * step
    for a in range(aisles):
        x = x0 + a * gap
        ax.plot([x, x], [y0, top], color="#aab4bf", lw=1.6, zorder=0)
        for b in range(1, bays + 1):
            for side in (-0.36, 0.14):
                shape = {"fc": "#e3e7eb", "ec": "white"}
                ax.add_patch(
                    plt.Rectangle((x + side, y0 + (b - 0.42) * step), 0.22, 0.84 * step, **shape)
                )
            if (a + 1, b) in picks:
                ax.scatter([x], [y0 + b * step], s=260, color=GOLD, zorder=3)
                name = picks[a + 1, b]
                ax.text(x, y0 + b * step, name, ha="center", va="center", color="white", zorder=4)
        for b in (b for n, b in blocked if n == a + 1):
            ax.text(x, y0 + (b + 0.5) * step, "×", ha="center", va="center", fontsize=20, color=INK)
    for y in (y0, top):
        ax.plot([x0, x0 + (aisles - 1) * gap], [y, y], color="#aab4bf", lw=1.6, zorder=0)
    return top


def graph(path):
    """倉庫の通路から、立ち寄る点どうしの距離の表を作る流れを示す。"""
    fig, ax = canvas(12, 4.8)
    ax.text(
        0.2,
        4.5,
        "通路でしかつながっていない所を、点どうしの距離に直す（倉庫のピッキング）",
        fontsize=14,
        color=INK,
    )
    shelves(ax, 1.0, 0.8, 4, 6, 1.1, 0.45, {(1, 4): "ア", (3, 5): "イ", (4, 2): "ウ"}, ((3, 3),))
    box(ax, 1.0, 0.7, 0.5, 0.3, "台", "#cfe9e2", 11)
    ax.annotate(
        "", (6.6, 2.3), (5.0, 2.3), arrowprops={"arrowstyle": "-|>", "lw": 2, "color": GREEN}
    )
    ax.text(5.8, 2.5, "最短路を計算", ha="center", color=GREEN)
    spots = {"台": (7.4, 0.9), "ア": (8.0, 3.4), "イ": (10.8, 3.6), "ウ": (11.0, 1.2)}
    names = list(spots)
    for k, a in enumerate(names):
        for b in names[k + 1 :]:
            ax.plot(*zip(spots[a], spots[b], strict=True), color="#aab4bf", lw=1.6, zorder=0)
    for name, (x, y) in spots.items():
        box(ax, x, y, 0.5, 0.42, name, "#cfe9e2" if name == "台" else "#f3d9c8", 13)
    ax.text(
        0.2,
        0.15,
        "× は通れない所。左のグラフには枝がない組が多いが、右はどの2点の間にも距離がある。",
        color=INK,
    )
    save(fig, path)


def small_case(path):
    """小例の倉庫と、集める3品を描く。"""
    fig, ax = canvas(7.5, 5.2)
    ax.text(0.2, 4.9, "手で追える小例（倉庫のピッキング）", fontsize=14, color=INK)
    top = shelves(ax, 2.4, 0.8, 2, 4, 2.4, 0.75, {(1, 2): "ア", (2, 3): "イ", (2, 1): "ウ"})
    box(ax, 2.4, 0.7, 0.6, 0.36, "台", "#cfe9e2", 12)
    ax.text(3.6, 0.5, "4m", ha="center", color=GREEN, fontsize=12)
    ax.text(3.6, top + 0.12, "4m", ha="center", color=GREEN, fontsize=12)
    ax.text(1.75, 1.9, "棚1つで2m", ha="right", color=GREEN, fontsize=12)
    ax.text(1.75, top - 0.35, "棚4から\n奥まで1m", ha="right", color=GREEN, fontsize=12)
    save(fig, path)


if __name__ == "__main__":
    graph(ROOT / "img/graph.png")
    small_case(ROOT / "img/small_case.png")
