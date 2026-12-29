"""輸送計画の時刻表と、地図・積荷の変化の図を作る。"""

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import ROOT, RULES, audit, clock, empty_minutes, read_data, solve, timeline

HALO = [withStroke(linewidth=3.5, foreground="white")]
PLAN = ("最適な輸送計画（基本条件）", "output/optimal_plan.png")
COLORS = ("#2a78d6", "#d9541e", "#13895f", "#8a4fc4", "#b07a00", "#c43d7a", "#5c6b7a")


def plan_rows(data, routes):
    """1行が、1台のトラックの1回の積み降ろしの明細にする。

    Returns
    -------
    pandas.DataFrame
        トラック、時刻、場所、荷物、作業、枚数、作業の後の積荷。
    """
    rows = []
    for truck, v in enumerate(routes, 1):
        for kind, stop, place, begin, _, load in timeline(data, v.stops, v.depart)[0]:
            if kind in ("積む", "降ろす"):
                job = data.jobs[abs(stop) - 1]
                rows.append(
                    {
                        "truck": truck,
                        "time": clock(begin),
                        "place": data.places[place][0],
                        "job": job.name,
                        "work": kind,
                        "pallets": job.load,
                        "on_board": load - (job.load if kind == "降ろす" else 0),
                        "due": clock(job.due) if kind == "降ろす" else "",
                    }
                )
    return pd.DataFrame(rows)


def summary(data, routes):
    """案の、費用・台数・移動時間・空で走る時間をまとめる。"""
    cost, problems = audit(data, routes)
    return {
        "cost": cost,
        "trucks": len(routes),
        "travel": sum(v.travel for v in routes),
        "empty": empty_minutes(data, routes),
        "problems": len(problems),
    }


def draw_map(ax, data, routes):
    """車庫と工場の位置と、トラックごとの回る順を描く。空で走る道は点線にする。"""
    count = {}
    for v, color in zip(routes, COLORS, strict=False):
        here = 0
        for kind, _, place, *_, load in timeline(data, v.stops, v.depart)[0]:
            if kind != "移動" or place == here:
                continue
            # 同じ2点を通る線が重ならないように、本数に応じて曲げる。
            key = (min(here, place), max(here, place))
            count[key] = n = count.get(key, 0) + 1
            bend = (n // 2) * 0.14 * (1 if n % 2 else -1) * (1 if here < place else -1)
            style = {
                "arrowstyle": "-|>",
                "color": color,
                "lw": 2.2 if load else 1.4,
                "linestyle": "-" if load else (0, (4, 3)),
                "shrinkA": 14,
                "shrinkB": 14,
                "connectionstyle": f"arc3,rad={bend}",
            }
            ends = [data.places[p][1:] for p in (place, here)]
            ax.annotate("", ends[0], ends[1], arrowprops=style, zorder=1)
            here = place
    for i, (name, x, y) in enumerate(data.places):
        color, marker = ("#8a949e", "s") if i == 0 else (draw.INK, "o")
        ax.scatter([x], [y], s=330, color=color, marker=marker, zorder=2)
        ax.text(x, y - 0.95, name, ha="center", va="top", fontsize=12, path_effects=HALO, zorder=3)
    ax.set(aspect="equal")
    ax.margins(0.12)
    ax.set_title("実線は荷物を積んで走る道、点線は空で走る道", loc="left", fontsize=13)
    ax.axis("off")


def draw_loads(ax, data, routes):
    """トラックごとに、横軸を時刻、高さを積んでいる枚数にして、積荷の変化を描く。"""
    cap = data.capacity
    gap = cap * 1.9
    for row, (v, color) in enumerate(zip(routes, COLORS, strict=False)):
        bottom = -row * gap
        rows = timeline(data, v.stops, v.depart)[0]
        for kind, _, _, begin, finish, load in rows:
            face = color if kind == "移動" else "#c9ced4"
            ax.fill_between([begin, finish], bottom, bottom + load, color=face, alpha=0.75, lw=0)
            if load and kind == "移動" and finish - begin > 12:
                text = f"{load}枚"
                ax.text((begin + finish) / 2, bottom + 0.35, text, ha="center", color="white")
        span = [v.depart, v.back]
        ax.plot(span, [bottom, bottom], color=color, lw=1.5)
        ax.plot(span, [bottom + cap] * 2, color="#b3401a", lw=1.3)
        groups = []
        for kind, stop, place, begin, finish, _ in rows:
            if kind not in ("積む", "降ろす"):
                continue
            text = ("＋" if stop > 0 else "−") + data.jobs[abs(stop) - 1].name
            if groups and groups[-1][0] == place:
                groups[-1][1].append(text)
                groups[-1][3] = finish
            else:
                groups.append([place, [text], begin, finish])
        for place, texts, begin, finish in groups:
            text = f"{data.places[place][0]}\n{' '.join(texts)}"
            spot = ((begin + finish) / 2, bottom + cap + 0.4)
            ax.text(*spot, text, ha="center", va="bottom", fontsize=9.5, color=draw.INK)
        ax.text(v.depart - 8, bottom + cap / 2, f"{row + 1}台目", ha="right", color=color)
        ax.text(v.depart, bottom - 0.3, clock(v.depart), ha="center", va="top", fontsize=9)
        ax.text(v.back, bottom - 0.3, clock(v.back), ha="center", va="top", fontsize=9)
    first = min(v.depart for v in routes) // 60
    last = -(-max(v.back for v in routes) // 60)
    ax.set_xticks(
        [60 * h for h in range(first, last + 1)], [f"{h}時" for h in range(first, last + 1)]
    )
    ax.set(xlim=(60 * first - 50, 60 * last + 10))
    ax.set(ylim=(-(len(routes) - 1) * gap - 1.8, cap * 1.65), yticks=[])
    text = f"積んでいる枚数の変化。赤い線は積載量の{cap}枚。＋は積む、−は降ろす"
    ax.set_title(text, loc="left", fontsize=13)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.grid(axis="x", color="#e7e7e7", lw=0.8)
    ax.set_axisbelow(True)


def plan_picture(data, routes, path, title):
    """一つの案を、左に地図、右に積荷の変化として、1枚に描く。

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
    size = (20, 2.6 + 2.2 * max(len(routes), 3))
    fig, axes = plt.subplots(1, 2, figsize=size, gridspec_kw={"width_ratios": (1, 1.55)})
    draw_map(axes[0], data, routes)
    draw_loads(axes[1], data, routes)
    row = summary(data, routes)
    text = f"{title}：{row['trucks']}台、移動{row['travel']}分（空{row['empty']}分）、"
    fig.suptitle(f"{text}{row['cost']:,}円", x=0.012, ha="left", fontsize=17, color=draw.INK)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    draw.save(fig, path)


def main():
    """基本条件を解き、時刻表と図を output/ に保存する。"""
    data = read_data()
    found, old = solve(data), solve(data, rule=RULES[2])
    rows = plan_rows(data, found.routes)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    plan_picture(data, found.routes, ROOT / PLAN[1], "工場間の部品輸送の最適解（基本条件）")
    old_path = ROOT / "output/current_plan.png"
    plan_picture(data, old.routes, old_path, "積み合わせない部品輸送（基本条件）")
    both = pd.DataFrame(
        [
            {"plan": "積み合わせない"} | summary(data, old.routes),
            {"plan": "提案"} | summary(data, found.routes),
        ]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    before, after = both.iloc[0], both.iloc[1]
    tiles = [
        ("費用（1日）", f"{before['cost']:,} → {after['cost']:,} 円"),
        ("移動", f"{before['travel']} → {after['travel']} 分"),
        ("空で走る時間", f"{before['empty']} → {after['empty']} 分"),
    ]
    tables = {
        "提案の時刻表": rows,
        "積み合わせない案の時刻表": plan_rows(data, old.routes),
        "比較": both,
    }
    images = [(PLAN[0], ROOT / PLAN[1]), ("積み合わせない案", old_path)]
    path = ROOT / "output/optimal_plan.html"
    charts.export(path, "工場間の部品輸送の計画", tiles, {}, tables, images)


if __name__ == "__main__":
    main()
