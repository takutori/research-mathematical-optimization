"""配送計画の予定表と、地図・時刻の図を作る。"""

from itertools import pairwise

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import ROOT, audit, by_hand, clock, read_data, solve, timeline

HALO = [withStroke(linewidth=3.5, foreground="white")]
PLAN = ("最適な配送計画（基本条件）", "output/optimal_plan.png")
TRUCKS = (
    "#2a78d6",
    "#d9541e",
    "#13895f",
    "#8a4fc4",
    "#b07a00",
    "#c43d7a",
    "#5c6b7a",
    "#0b8fa3",
)


def truck_names(data, routes):
    """車庫ごとの通し番号で、トラックに名前を付ける。例：北1。"""
    count, names = {}, []
    for v in routes:
        count[v.depot] = count.get(v.depot, 0) + 1
        names.append(f"{data.name(v.depot)[0]}{count[v.depot]}")
    return names


def plan_rows(data, routes):
    """1行が一つの行動の予定表にする。

    Returns
    -------
    pandas.DataFrame
        トラック、始まり、終わり、行動、場所、分、約束の時間帯、降ろす台数。
    """
    rows = []
    for name, v in zip(truck_names(data, routes), routes, strict=True):
        for kind, i, begin, finish in timeline(data, v.depot, v.order, v.depart)[0]:
            s = data.store(i) if kind == "荷降ろし" else None
            rows.append(
                {
                    "truck": name,
                    "begin": clock(begin),
                    "finish": clock(finish),
                    "action": kind,
                    "place": data.name(i),
                    "minutes": finish - begin,
                    "window": f"{clock(s.early)}〜{clock(s.late)}" if s else "",
                    "demand": s.demand if s else "",
                }
            )
    return pd.DataFrame(rows)


def summary(data, routes):
    """案の、費用・台数・移動・待ち・積載率をまとめる。"""
    rows = [r for v in routes for r in timeline(data, v.depot, v.order, v.depart)[0]]
    cost, problems = audit(data, routes)
    return {
        "cost": cost,
        "trucks": len(routes),
        "travel": sum(b - a for kind, _, a, b in rows if kind == "移動"),
        "wait": sum(b - a for kind, _, a, b in rows if kind == "待ち"),
        "load_rate": round(sum(v.load for v in routes) / len(routes) / data.capacity, 3),
        "problems": len(problems),
    }


def draw_map(ax, data, routes):
    """車庫と店の位置と、トラックごとの回る順を描く。"""
    spots = [(p.x, p.y) for p in (*data.depots, *data.stores)]
    for name, v, color in zip(truck_names(data, routes), routes, TRUCKS, strict=False):
        for a, b in pairwise([v.depot, *v.order, v.depot]):
            style = {
                "arrowstyle": "-|>",
                "color": color,
                "lw": 2,
                "shrinkA": 11,
                "shrinkB": 12,
            }
            ax.annotate("", spots[b], spots[a], arrowprops=style, zorder=1)
        for k, i in enumerate(v.order, 1):
            (x, y), s = spots[i], data.store(i)
            ax.scatter([x], [y], s=380, color=color, zorder=2)
            ax.text(x, y, k, ha="center", va="center", color="white", fontsize=12, zorder=3)
            text = f"{s.name}　{s.demand}台"
            style = {"ha": "center", "va": "top", "fontsize": 10, "path_effects": HALO}
            ax.text(x, y - 0.75, text, color=draw.INK, zorder=4, **style)
        ax.plot([], [], color=color, lw=3, label=f"{name}（{v.load}台）")
    for d in data.depots:
        ax.scatter([d.x], [d.y], s=620, marker="s", color=draw.INK, zorder=3)
        ax.text(d.x, d.y, d.name[0], ha="center", va="center", color="white", fontsize=14, zorder=4)
    ax.set(aspect="equal")
    ax.margins(0.09)
    ax.legend(ncols=5, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), fontsize=11)
    ax.axis("off")


def draw_day(ax, data, routes):
    """店を行、時刻を横軸にして、約束の時間帯と、実際の移動・待ち・荷降ろしを描く。"""
    labels, row = [], 0
    for name, v, color in zip(truck_names(data, routes), routes, TRUCKS, strict=False):
        rows = timeline(data, v.depot, v.order, v.depart)[0]
        for k, i in enumerate(v.order, 1):
            s = data.store(i)
            ax.barh(row, s.late - s.early, 0.86, s.early, color="#dcebfb", zorder=0)
            for kind, place, begin, finish in rows:
                if place == i or (kind == "移動" and place == v.depot and k == len(v.order)):
                    shade = {"移動": "#c2c8ce", "待ち": "#ffffff", "荷降ろし": color}[kind]
                    edge = {"edgecolor": "#8a949e", "hatch": "///"} if kind == "待ち" else {}
                    ax.barh(row, finish - begin, 0.46, begin, color=shade, zorder=2, lw=0.6, **edge)
                    if kind == "荷降ろし":
                        style = {"va": "center", "ha": "center", "color": "white", "fontsize": 9}
                        ax.text((begin + finish) / 2, row, clock(begin), zorder=3, **style)
            labels.append((row, f"{name}-{k}　{s.name}", color))
            row += 1
        ax.text(v.back + 5, row - 1, f"{clock(v.back)}に戻る", va="center", fontsize=10)
        row += 0.5
    ax.set_yticks([r for r, _, _ in labels], [t for _, t, _ in labels], fontsize=11)
    for tick, (_, _, color) in zip(ax.get_yticklabels(), labels, strict=True):
        tick.set_color(color)
    first = min(v.depart for v in routes) // 60 * 60
    last = max([v.back for v in routes] + [s.late for s in data.stores])
    ticks = range(first, last + 61, 60)
    ax.set_xticks(ticks, [clock(t) for t in ticks])
    ax.set(xlim=(first, last + 50), ylim=(row - 0.6, -0.7))
    ax.grid(axis="x", color="#e6e9ed", lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in ("#5c6b7a", "#c2c8ce", "#dcebfb")]
    handles.insert(2, plt.Rectangle((0, 0), 1, 1, fc="white", ec="#8a949e", hatch="///"))
    text = ["荷降ろし（トラックの色）", "移動", "待ち", "始めてよい時間帯"]
    ax.legend(handles, text, ncols=4, frameon=False, loc="lower left", bbox_to_anchor=(0, 1))


def plan_picture(data, routes, path, title):
    """一つの案を、左に地図、右に時刻の帯として、1枚に描く。

    Parameters
    ----------
    data : Data
        入力。
    routes : sequence of Route
        使うルート。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(19.5, 9.5), gridspec_kw={"width_ratios": (1.15, 1)})
    draw_map(axes[0], data, routes)
    draw_day(axes[1], data, routes)
    row = summary(data, routes)
    text = f"{title}：{row['trucks']}台、移動{row['travel']}分、{row['cost']:,}円"
    fig.suptitle(text, x=0.012, ha="left", fontsize=17, color=draw.INK)
    note = "四角は車庫、丸の数字は回る順、店の名前の横は納品するかご車の台数。"
    note += f"積載量は{data.capacity}台。"
    fig.text(0.012, 0.01, note, fontsize=11.5, color=draw.INK)
    fig.tight_layout(rect=(0, 0.03, 1, 0.98))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found, now = solve(data), by_hand(data)
    rows = plan_rows(data, found.routes)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    plan_picture(data, found.routes, ROOT / PLAN[1], "食品卸の店舗配送の最適解（基本条件）")
    old_path = ROOT / "output/current_plan.png"
    plan_picture(data, now, old_path, "今のやり方での店舗配送（基本条件）")
    both = pd.DataFrame(
        [
            {"plan": "今のやり方"} | summary(data, now),
            {"plan": "提案"} | summary(data, found.routes),
        ]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    old, new = both.iloc[0], both.iloc[1]
    tiles = [
        ("費用（1日）", f"{old['cost']:,} → {new['cost']:,} 円"),
        ("トラック", f"{old['trucks']} → {new['trucks']} 台"),
        ("移動時間", f"{old['travel']} → {new['travel']} 分"),
    ]
    tables = {"提案の予定": rows, "今のやり方の予定": plan_rows(data, now), "比較": both}
    images = [(PLAN[0], ROOT / PLAN[1]), ("今のやり方", old_path)]
    path = ROOT / "output/optimal_plan.html"
    charts.export(path, "食品卸の店舗配送の計画", tiles, {}, tables, images)


if __name__ == "__main__":
    main()
