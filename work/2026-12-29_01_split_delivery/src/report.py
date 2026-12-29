"""配送計画の明細と、地図・積み合わせの図を作る。"""

from itertools import pairwise

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import ROOT, audit, by_hand, read_data, solve, visits_of

HALO = [withStroke(linewidth=3.5, foreground="white")]
PLAN = ("最適な配送計画（基本条件）", "output/optimal_plan.png")
COLORS = (
    "#2a78d6",
    "#d9541e",
    "#13895f",
    "#8a4fc4",
    "#b07a00",
    "#c43d7a",
    "#5c6b7a",
    "#0b8fa3",
    "#8c4b2f",
    "#4a5bd4",
    "#6b8e23",
)


def arrange(trucks):
    """見やすいように、回る件数の少ない順、届け先の番号の順に並べる。"""
    return sorted(trucks, key=lambda t: (len(t.route.order), t.route.order, -sum(t.drops)))


def plan_rows(data, trucks):
    """1行が、1台のトラックの1回の荷降ろしの明細にする。

    Returns
    -------
    pandas.DataFrame
        トラック、順番、届け先、降ろす枚数、注文の枚数、その届け先の荷受けの回数。
    """
    visits = visits_of(trucks)
    rows = []
    for k, t in enumerate(arrange(trucks), 1):
        for place, (i, n) in enumerate(zip(t.route.order, t.drops, strict=True), 1):
            rows.append(
                {
                    "truck": k,
                    "stop": place,
                    "place": data.name(i),
                    "pallets": n,
                    "demand": data.customers[i - 1].demand,
                    "visits": visits[i],
                }
            )
    return pd.DataFrame(rows)


def summary(data, trucks):
    """案の、費用・台数・移動・荷受けの回数・積載率をまとめる。"""
    cost, problems = audit(data, trucks)
    return {
        "cost": cost,
        "trucks": len(trucks),
        "travel": sum(t.route.travel for t in trucks),
        "visits": sum(visits_of(trucks).values()),
        "load_rate": round(sum(sum(t.drops) for t in trucks) / len(trucks) / data.capacity, 3),
        "problems": len(problems),
    }


def split_ids(data, trucks):
    """2回以上に分けて受け取る届け先の番号。"""
    visits = visits_of(trucks)
    return {i for i in data.ids if visits[i] > 1}


def draw_map(ax, data, trucks):
    """資材センターと届け先の位置と、トラックごとの回る順を描く。"""
    spots = [data.depot, *((c.x, c.y) for c in data.customers)]
    split, count = split_ids(data, trucks), {}
    for t, color in zip(arrange(trucks), COLORS, strict=False):
        for a, b in pairwise([0, *t.route.order, 0]):
            # 同じ2点を通る線が重ならないように、本数に応じて曲げる。
            key = (min(a, b), max(a, b))
            count[key] = n = count.get(key, 0) + 1
            bend = (n // 2) * 0.13 * (1 if n % 2 else -1) * (1 if a < b else -1)
            style = {
                "arrowstyle": "-|>",
                "color": color,
                "lw": 2,
                "shrinkA": 13,
                "shrinkB": 13,
                "connectionstyle": f"arc3,rad={bend}",
            }
            ax.annotate("", spots[b], spots[a], arrowprops=style, zorder=1)
    for i in data.ids:
        (x, y), c = spots[i], data.customers[i - 1]
        ink, back = ("white", draw.INK) if i in split else (draw.INK, "white")
        ax.scatter([x], [y], s=520, color=back, edgecolor=draw.INK, lw=1.5, zorder=2)
        ax.text(x, y, c.demand, ha="center", va="center", color=ink, fontsize=12, zorder=3)
        style = {"ha": "center", "va": "top", "fontsize": 10.5, "path_effects": HALO}
        ax.text(x, y - 0.8, c.name, color=draw.INK, zorder=4, **style)
    x, y = data.depot
    ax.scatter([x], [y], s=1500, marker="s", color="#8a949e", zorder=3)
    ax.text(x, y, "資材\nセンター", ha="center", va="center", color="white", fontsize=9, zorder=4)
    ax.set(aspect="equal")
    ax.margins(0.1)
    text = "丸の数字は注文の枚数。黒い丸は、何回かに分けて届ける届け先"
    ax.set_title(text, loc="left", fontsize=13)
    ax.axis("off")


def draw_loads(ax, data, trucks):
    """トラックを行、枚数を横軸にして、何を何枚積むかを描く。"""
    split, trucks = split_ids(data, trucks), arrange(trucks)
    for row, (t, color) in enumerate(zip(trucks, COLORS, strict=False)):
        left = 0
        for i, n in zip(t.route.order, t.drops, strict=True):
            ax.barh(row, n, 0.62, left, color=color, edgecolor="white", lw=2.5)
            text = f"{data.name(i)}\n{n}枚"
            if i in split:
                text += f"（{data.customers[i - 1].demand}枚のうち）"
            style = {"ha": "center", "va": "center", "color": "white", "fontsize": 10}
            size = {"fontsize": 8.5} if n <= 2 else {}
            ax.text(left + n / 2, row, text, linespacing=1.3, **(style | size))
            left += n
        if left < data.capacity:
            text = f"空き{data.capacity - left}"
            ax.text(left + 0.1, row, text, va="center", fontsize=10, color="#5c6b7a")
    names = [f"{k}台目" for k in range(1, len(trucks) + 1)]
    ax.set_yticks(range(len(trucks)), names, fontsize=12)
    for tick, color in zip(ax.get_yticklabels(), COLORS, strict=False):
        tick.set_color(color)
    ax.axvline(data.capacity, color="#b3401a", lw=1.6)
    ax.set(xlim=(0, data.capacity + 0.6), ylim=(len(trucks) - 0.5, -0.6))
    ax.set_xticks(range(0, data.capacity + 1, 2))
    ax.set_xlabel("積むパレットの枚数（左から降ろす順）", fontsize=12)
    ax.set_title(f"積み合わせ。赤い線は積載量の{data.capacity}枚", loc="left", fontsize=13)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0)


def plan_picture(data, trucks, path, title):
    """一つの案を、左に地図、右に積み合わせとして、1枚に描く。

    Parameters
    ----------
    data : Data
        入力。
    trucks : sequence of Truck
        1台ごとの仕事。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(19.5, 9), gridspec_kw={"width_ratios": (1.1, 1)})
    draw_map(axes[0], data, trucks)
    draw_loads(axes[1], data, trucks)
    row = summary(data, trucks)
    text = f"{title}：{row['trucks']}台、移動{row['travel']}分、荷受け{row['visits']}回、"
    fig.suptitle(f"{text}{row['cost']:,}円", x=0.012, ha="left", fontsize=17, color=draw.INK)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found, now = solve(data), by_hand(data)
    rows = plan_rows(data, found.trucks)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    plan_picture(data, found.trucks, ROOT / PLAN[1], "建材の分割配送の最適解（基本条件）")
    old_path = ROOT / "output/current_plan.png"
    plan_picture(data, now, old_path, "今のやり方での建材の配送（基本条件）")
    both = pd.DataFrame(
        [
            {"plan": "今のやり方"} | summary(data, now),
            {"plan": "提案"} | summary(data, found.trucks),
        ]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    old, new = both.iloc[0], both.iloc[1]
    tiles = [
        ("費用（1日）", f"{old['cost']:,} → {new['cost']:,} 円"),
        ("トラック", f"{old['trucks']} → {new['trucks']} 台"),
        ("荷受けの回数", f"{old['visits']} → {new['visits']} 回"),
    ]
    tables = {"提案の明細": rows, "今のやり方の明細": plan_rows(data, now), "比較": both}
    images = [(PLAN[0], ROOT / PLAN[1]), ("今のやり方", old_path)]
    path = ROOT / "output/optimal_plan.html"
    charts.export(path, "建材の分割配送の計画", tiles, {}, tables, images)


if __name__ == "__main__":
    main()
