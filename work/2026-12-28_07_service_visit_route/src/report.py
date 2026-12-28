"""1日の訪問の予定表と、地図・時刻の図を作る。"""

from itertools import pairwise

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import (
    ROOT,
    by_hand,
    clock,
    distance,
    lunch_place,
    read_data,
    solve,
    timeline,
)

HALO = [withStroke(linewidth=3.5, foreground="white")]
PLAN = ("最適な1日の回り方（基本条件）", "output/optimal_plan.png")
COLORS = {"作業": "#2a78d6", "移動": "#eb6834", "昼休み": "#8a949e", "待ち": "#d5dae0"}


def plan_rows(data, order, lunch):
    """1行が一つの行動の予定表にする。

    Parameters
    ----------
    data : Data
        入力。
    order : sequence of int
        訪ねる順。
    lunch : int
        昼休みを取る点。

    Returns
    -------
    pandas.DataFrame
        始まり、終わり、行動、場所、分、約束の時刻、点。
    """
    rows = []
    for kind, i, begin, finish in timeline(data, order, lunch)[0]:
        v = data.customers[i - 1] if i and kind == "作業" else None
        rows.append(
            {
                "begin": clock(begin),
                "finish": clock(finish),
                "action": kind,
                "place": data.name(i),
                "minutes": finish - begin,
                "window": f"{clock(v.early)}〜{clock(v.late)}" if v else "",
                "points": v.points if v else "",
            }
        )
    return pd.DataFrame(rows)


def summary(data, order, lunch):
    """案の、件数・点・移動・作業・待ち・戻る時刻をまとめる。"""
    rows, back, problems = timeline(data, order, lunch)
    spent = {k: sum(b - a for kind, _, a, b in rows if kind == k) for k in COLORS}
    return {
        "visits": len(order),
        "points": sum(data.customers[i - 1].points for i in order),
        "travel": spent["移動"],
        "work": spent["作業"],
        "wait": spent["待ち"],
        "back": clock(back),
        "problems": len(problems),
    }


def draw_map(ax, data, order):
    """客先の位置と、回る順を描く。"""
    spots = [data.office, *((v.x, v.y) for v in data.customers)]
    path = [0, *order, 0]
    for a, b in pairwise(path):
        style = {
            "arrowstyle": "-|>",
            "color": COLORS["移動"],
            "lw": 2,
            "shrinkA": 13,
            "shrinkB": 13,
        }
        ax.annotate("", spots[b], spots[a], arrowprops=style, zorder=1)
    for i, (x, y) in enumerate(spots):
        visited = i in order
        color = draw.INK if i == 0 else COLORS["作業"] if visited else "#c3c9d0"
        ax.scatter([x], [y], s=430 if visited or not i else 190, color=color, zorder=2)
        mark = "社" if i == 0 else str(order.index(i) + 1) if visited else ""
        ax.text(x, y, mark, ha="center", va="center", color="white", fontsize=12, zorder=3)
        v = data.customers[i - 1] if i else None
        text = f"{v.name}\n{v.points}点{'・必須' if v.must else ''}" if v else "営業所"
        ink = draw.INK if visited or not i else "#7b8794"
        ax.text(
            x,
            y - 0.5,
            text,
            ha="center",
            va="top",
            fontsize=10,
            color=ink,
            linespacing=1.25,
            path_effects=HALO,
            zorder=3,
        )
    ax.set(xlim=(0, 16), ylim=(-0.6, 12), aspect="equal")
    ax.set_title("回る順（数字）。灰色は、今日は回らない客先", loc="left", fontsize=13)
    ax.axis("off")


def draw_day(ax, data, order, lunch):
    """横軸を時刻にして、約束の時間帯と、実際の作業・移動・昼休みを描く。"""
    rows, back, _ = timeline(data, order, lunch)
    place = {i: k for k, i in enumerate((*order, 0))}
    for i in order:
        v = data.customers[i - 1]
        begin, finish = max(v.early, data.start), min(v.late, data.end)
        ax.barh(place[i], finish - begin, 0.82, begin, color="#dcebfb", zorder=0)
    for kind, i, begin, finish in rows:
        # 出発前の昼休みは、最初の行に描く。
        row = place[i] if begin > data.start or i else 0
        ax.barh(row, finish - begin, 0.42, begin, color=COLORS[kind], zorder=2)
        if kind in ("作業", "昼休み"):
            text = clock(begin) if kind == "作業" else "昼休み"
            style = {"ha": "center", "va": "center", "fontsize": 9.5, "color": "white"}
            ax.text((begin + finish) / 2, row, text, zorder=3, **style)
    ax.text(
        back + 6,
        place[0],
        f"{clock(back)}に戻る",
        va="center",
        fontsize=11,
        color=draw.INK,
    )
    names = [f"{k + 1}  {data.name(i)}" for i, k in list(place.items())[:-1]] + ["営業所"]
    ax.set_yticks(range(len(names)), names, fontsize=11.5)
    ax.set_ylim(len(names) - 0.4, -0.6)
    ticks = range(data.start - data.start % 60, data.end + 61, 60)
    ax.set_xticks(ticks, [clock(t) for t in ticks])
    ax.set_xlim(data.start - 10, max(data.end, back) + 65)
    ax.axvline(data.end, color="#b3401a", lw=1.6)
    ax.grid(axis="x", color="#e6e9ed", lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in COLORS.values()]
    handles.append(plt.Rectangle((0, 0), 1, 1, color="#dcebfb"))
    labels = [*COLORS, "作業を始めてよい時間帯"]
    ax.legend(handles, labels, ncols=5, frameon=False, loc="lower left", bbox_to_anchor=(0, 1))


def plan_picture(data, order, lunch, path, title):
    """一つの案を、左に地図、右に時刻の帯として、1枚に描く。

    Parameters
    ----------
    data : Data
        入力。
    order, lunch : sequence of int, int
        訪ねる順と、昼休みを取る点。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(19, 8), gridspec_kw={"width_ratios": (1, 1.15)})
    draw_map(axes[0], data, order)
    draw_day(axes[1], data, order, lunch)
    row = summary(data, order, lunch)
    text = f"{title}：{row['visits']}件、{row['points']}点、移動{row['travel']}分"
    fig.suptitle(text, x=0.012, ha="left", fontsize=17, color=draw.INK)
    note = "赤い線は終業の時刻。昼休みは、作業が終わった場所で取り、そのあと移動する。"
    fig.text(0.012, 0.01, note, fontsize=11.5, color=draw.INK)
    fig.tight_layout(rect=(0, 0.03, 1, 0.97))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found = solve(data)
    # 同じ順でも、昼休みの場所で待ち時間が変わる。最も早く戻れる場所を選ぶ。
    lunch = lunch_place(data, found.order)
    now, now_lunch = by_hand(data)
    rows = plan_rows(data, found.order, lunch)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    title = "保守点検の訪問計画の最適解（基本条件）"
    plan_picture(data, found.order, lunch, ROOT / PLAN[1], title)
    old_path = ROOT / "output/current_plan.png"
    plan_picture(data, now, now_lunch, old_path, "今のやり方での訪問計画（基本条件）")
    both = pd.DataFrame(
        [
            {"plan": "今のやり方"} | summary(data, now, now_lunch),
            {"plan": "提案"} | summary(data, found.order, lunch),
        ]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    new, old = both.iloc[1], both.iloc[0]
    tiles = [
        ("優先度の点の合計", f"{old['points']} → {new['points']} 点"),
        ("訪ねる件数", f"{old['visits']} → {new['visits']} 件"),
        ("移動時間", f"{distance(data, now)} → {distance(data, found.order)} 分"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "保守点検の1日の訪問計画",
        tiles,
        {},
        {
            "提案の予定": rows,
            "今のやり方の予定": plan_rows(data, now, now_lunch),
            "比較": both,
        },
        [(PLAN[0], ROOT / PLAN[1]), ("今のやり方", old_path)],
    )


if __name__ == "__main__":
    main()
