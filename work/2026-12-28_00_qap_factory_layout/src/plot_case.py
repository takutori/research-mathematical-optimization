"""問題文の説明図と、最適化の前後のレイアウト図を作る。"""

from itertools import pairwise

import pandas as pd
from matplotlib.patches import Rectangle

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .report import EMPTY, FAR, FIXED, LONG, MOVED, SHORT, STILL
from .solver import ROOT, audit, read_data

GRAY = "#8b97a3"


def workflow():
    """レイアウトを見直す業務の流れを描く。"""
    fig, ax = canvas(13, 2.4)
    steps = [
        "半年ごとに\n生産の見込みを集める",
        "床と配管、離す決まりを\n確かめる",
        "動かす設備と\n置き場所を決める",
        "連休に工事をして\n設備を動かす",
    ]
    for n, text in enumerate(steps):
        x = 1.6 + 3.25 * n
        box(ax, x, 1.2, 2.6, 1.2, text, PALE if n == 2 else BLUE)
        if n < 3:
            arrow(ax, (x + 1.35, 1.2), (x + 1.9, 1.2))
    save(fig, ROOT / "img/workflow.png")


def small_case():
    """手で追える小例を描く。"""
    fig, ax = canvas(9, 2.9)
    for n, (name, k) in enumerate((("P", "左"), ("Q", "中"), ("R", "右"))):
        box(ax, 1.7 + 2.8 * n, 1.1, 1.0, 0.7, name, size=15)
        ax.text(1.7 + 2.8 * n, 0.4, f"区画：{k}", ha="center", fontsize=12, color=INK)
    for a, b, text in ((1.7, 4.5, "1日2パレット"), (4.5, 7.3, "1日1パレット")):
        ax.plot([a + 0.55, b - 0.55], [1.1, 1.1], color=INK, lw=1.6)
        ax.text((a + b) / 2, 1.2, text, ha="center", fontsize=12, color=INK)
    ax.plot([1.7, 1.7, 7.3, 7.3], [1.5, 2.3, 2.3, 1.5], color=GOLD, lw=3.2)
    ax.text(4.5, 2.42, "1日5パレット", ha="center", fontsize=12, color=GOLD)
    save(fig, ROOT / "img/small_case.png")


def trip(data, plan, route):
    """1パレットが道順をたどる距離（m）を返す。"""
    return sum(data.distance(plan[a], plan[b]) for a, b in pairwise(route))


def floor(ax, data, plan, title, left=0.0, route=None):
    """工場の床に、設備と運搬の線を描く。

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        描画先。
    data : Data
        入力。
    plan : dict
        設備から区画への対応。
    title : str
        図の上の見出し。
    left : float
        左端の位置（m）。
    route : tuple of str, optional
        指定すると、全体の運搬の代わりに、この道順だけを矢印で描く。
    """
    where = {i: (left + data.zones[k].x, data.zones[k].y) for i, k in plan.items()}
    for n, (a, b) in enumerate(pairwise(route or ())):
        style = {
            "arrowstyle": "-|>",
            "color": LONG,
            "lw": 2.4,
            "shrinkA": 20,
            "shrinkB": 20,
            "connectionstyle": f"arc3,rad={0.14 if n % 2 else -0.14}",
        }
        ax.annotate("", where[b], where[a], arrowprops=style, zorder=4)
    for (a, b), pallets in ({} if route else data.flows()).items():
        (x, y), (u, v) = where[a], where[b]
        color = LONG if data.distance(plan[a], plan[b]) >= FAR else SHORT
        ax.plot([x, u], [y, v], color=color, lw=0.6 + pallets / 7, alpha=0.75, zorder=1)
    inside = {k: i for i, k in plan.items()}
    for k, z in data.zones.items():
        i, x = inside.get(k), left + z.x
        moved = i is not None and data.machines[i].zone != k
        color = EMPTY
        if i:
            color = FIXED if data.machines[i].fixed else (MOVED if moved else STILL)
        edge, wide = (GREEN, 2.4) if z.strong else (GRAY, 0.8)
        ax.add_patch(
            Rectangle((x - 4.4, z.y - 2.9), 8.8, 5.8, fc=color, ec=edge, lw=wide, zorder=2)
        )
        middle = {"ha": "center", "va": "center", "zorder": 5}
        ax.text(x, z.y, i or "空き", fontsize=10.5, color=INK if i else GRAY, **middle)
        if moved:
            came = f"{data.machines[i].zone}から"
            ax.text(x, z.y - 1.9, came, fontsize=8.5, color=GOLD, **middle)
        ax.text(x - 4.0, z.y + 1.95, k, va="center", fontsize=7.5, color="#5b6670", zorder=5)
    ax.text(left + 1.6, 31.2, title, fontsize=14, color=INK)


def legend(ax, left, low, lines=True):
    """色の意味を、図の下に並べる。"""
    marks = [
        (MOVED, GRAY, "動かした設備"),
        (STILL, GRAY, "そのままの設備"),
        (FIXED, GRAY, "動かせない設備"),
        (EMPTY, GREEN, "床の強い区画（緑の枠）"),
    ]
    for n, (color, edge, text) in enumerate(marks):
        x = left + 16 * n
        ax.add_patch(Rectangle((x, low - 0.8), 2.6, 1.6, fc=color, ec=edge, lw=1.4))
        ax.text(x + 3.2, low, text, va="center", fontsize=11, color=INK)
    marks = [(LONG, f"{FAR}m以上の運搬"), (SHORT, f"{FAR}m未満の運搬（太いほど量が多い）")]
    for n, (color, text) in enumerate(marks if lines else []):
        x = left + 77.6 + 20 * n
        ax.plot([x, x + 3.5], [low, low], color=color, lw=4)
        ax.text(x + 4.3, low, text, va="center", fontsize=11, color=INK)


def field(width, height, inches):
    """m の座標で描く面を作る。"""
    fig, ax = canvas(inches, inches * height / width)
    ax.set(xlim=(0, width), ylim=(-5, height - 5))
    return fig, ax


def layouts(data, table):
    """最適化の前と後のレイアウトを、左右に並べて描く。

    Parameters
    ----------
    data : Data
        入力。
    table : pandas.DataFrame
        plans.csv の内容。
    """
    plans = {
        name: dict(zip(part["machine"], part["zone"], strict=True))
        for name, part in table.groupby("plan")
    }
    now, new = plans["今の配置"], plans["提案"]
    a, b = audit(data, now)["value"], audit(data, new)["value"]

    fig, ax = field(150, 39, 18)
    floor(ax, data, now, f"最適化の前：1日 {a:,.0f} パレット・m")
    floor(ax, data, new, f"最適化の後：1日 {b:,.0f} パレット・m（{1 - b / a:.0%}減）", 77)
    legend(ax, 1.6, -3)
    save(fig, ROOT / "output/optimal_plan.png")

    def saving(name):
        pallets, route = data.products[name]
        return pallets * (trip(data, now, route) - trip(data, new, route))

    name = max(data.products, key=saving)
    pallets, route = data.products[name]
    fig, ax = field(150, 39, 18)
    for plan, left, word in ((now, 0, "前"), (new, 77, "後")):
        length = trip(data, plan, route)
        title = f"{word}：{name}（1日{pallets:g}パレット）は、1パレットで {length:g}m 進む"
        floor(ax, data, plan, title, left, route)
    legend(ax, 1.6, -3, lines=False)
    save(fig, ROOT / "output/product_route.png")

    fig, ax = field(73, 39, 9.5)
    floor(ax, data, now, "今のレイアウト")
    for n, (color, edge, text) in enumerate(
        ((STILL, GRAY, "動かせる設備"), (FIXED, GRAY, "動かせない設備"), (EMPTY, GREEN, "床の強い区画（緑の枠）"))
    ):
        ax.add_patch(Rectangle((1.6 + 18 * n, -3.8), 2.6, 1.6, fc=color, ec=edge, lw=1.4))
        ax.text(4.8 + 18 * n, -3, text, va="center", fontsize=11, color=INK)
    save(fig, ROOT / "img/current_layout.png")


if __name__ == "__main__":
    workflow()
    small_case()
    layouts(read_data(), pd.read_csv(ROOT / "output/plans.csv", encoding="utf-8-sig"))
