"""問題文と数式化に載せる、物の流れと週ごとに広げたネットワークの図を作る。"""

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

from .solver import ROOT

INK, GREEN, GOLD, PALE, BLUE = "#16334b", "#006c63", "#a34a16", "#e2f3f0", "#eaf0f8"


def box(ax, x, y, width, height, text, color=BLUE, size=12):
    """角の丸い箱と、中央の文字を描く。

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        描画先。
    x, y, width, height : float
        箱の中心と大きさ。
    text, color : str
        箱の文字と色。
    size : float
        文字の大きさ。
    """
    ax.add_patch(
        FancyBboxPatch(
            (x - width / 2, y - height / 2),
            width,
            height,
            boxstyle="round,pad=0.03,rounding_size=0.09",
            fc=color,
            ec="none",
            zorder=2,
        )
    )
    ax.text(x, y, text, ha="center", va="center", fontsize=size, color=INK, zorder=3)


def arrow(ax, start, end, color=INK, style="-"):
    """始点から終点へ矢印を描く。

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        描画先。
    start, end : tuple of float
        両端の位置。
    color, style : str
        線の色と種類。
    """
    ax.annotate(
        "",
        end,
        start,
        arrowprops={"arrowstyle": "-|>", "lw": 1.8, "color": color, "linestyle": style},
        zorder=1,
    )


def supply_chain():
    """工場から倉庫を通って地域へ届く流れを描く。"""
    fig, ax = plt.subplots(figsize=(13, 5.6))
    ax.set(xlim=(0, 13), ylim=(0, 6.4))
    ax.axis("off")
    plants = {"西工場": 4.1, "東工場": 2.1}
    houses = {"関東倉庫": 4.9, "関西倉庫": 3.1, "九州倉庫": 1.3}
    regions = {"北日本": 5.35, "関東": 4.5, "中部": 3.65, "関西": 2.8, "中国・四国": 1.95, "九州": 1.1}
    for p, y in plants.items():
        for z in houses.values():
            arrow(ax, (2.55, y), (5.4, z))
        box(ax, 1.7, y, 1.6, 0.9, p, PALE)
    links = [(0, 0), (0, 1), (0, 2), (1, 2), (1, 3), (1, 4), (1, 5), (2, 5), (2, 4)]
    for w, r in links:
        arrow(ax, (7.25, list(houses.values())[w]), (10.4, list(regions.values())[r]))
    for w, y in houses.items():
        box(ax, 6.35, y, 1.7, 0.95, w)
    for r, y in regions.items():
        box(ax, 11.3, y, 1.7, 0.55, r, PALE, 11.5)
    for x, title, note in (
        (1.7, "作る", "通常生産と残業の上限"),
        (6.35, "ためる", "自社倉庫と外部倉庫の上限"),
        (11.3, "届ける", "週ごとの需要"),
    ):
        ax.text(x, 6.1, title, ha="center", fontsize=15, color=GREEN)
        ax.text(x, 0.35, note, ha="center", fontsize=12, color=GOLD)
    fig.savefig(ROOT / "img/supply_chain.png", dpi=140, bbox_inches="tight")
    plt.close(fig)


def time_network():
    """1工場・1倉庫・1地域を、3週間に広げたネットワークを描く。"""
    fig, ax = plt.subplots(figsize=(13, 6))
    ax.set(xlim=(0, 13), ylim=(0, 7))
    ax.axis("off")
    xs, demand = [3.2, 6.8, 10.4], [3, 4, 9]
    box(ax, 0.9, 6.2, 1.4, 0.8, "供給元", PALE)
    for t, (x, d) in enumerate(zip(xs, demand, strict=True), 1):
        ax.plot([0.9 if t == 1 else xs[t - 2], x], [6.85, 6.85], color=INK, lw=1.8)
        arrow(ax, (x, 6.87), (x, 5.33))
        ax.text(x + 0.15, 6.05, "作る（上限 5、残業 2）", color=GOLD, fontsize=11.5)
        box(ax, x, 4.9, 1.6, 0.8, f"工場 第{t}週", PALE)
        arrow(ax, (x, 4.5), (x, 3.55))
        ax.text(x + 0.15, 4.0, "運ぶ", color=GOLD, fontsize=11.5)
        box(ax, x, 3.1, 1.6, 0.8, f"倉庫 第{t}週")
        arrow(ax, (x, 2.7), (x, 1.75))
        ax.text(x + 0.15, 2.2, "届ける", color=GOLD, fontsize=11.5)
        box(ax, x, 1.3, 1.6, 0.8, f"地域 第{t}週\n需要 {d}", PALE)
        end = xs[t] - 0.85 if t < 3 else 12.2
        arrow(ax, (x + 0.85, 3.1), (end, 3.1), GREEN)
        ax.text((x + 0.85 + end) / 2, 3.25, "来週へ残す" if t < 3 else "残す", ha="center", color=GREEN, fontsize=11.5)
    ax.plot([0.9, 0.9], [6.63, 6.85], color=INK, lw=1.8)
    ax.text(12.3, 3.1, "計画の\n終わり", va="center", color=INK, fontsize=11.5)
    fig.savefig(ROOT / "img/time_network.png", dpi=140, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    fonts = ["Meiryo", "Yu Gothic", "Noto Sans CJK JP", "Hiragino Sans"]
    names = font_manager.get_font_names()
    plt.rcParams["font.family"] = next(f for f in fonts if f in names)
    (ROOT / "img").mkdir(exist_ok=True)
    supply_chain()
    time_network()
