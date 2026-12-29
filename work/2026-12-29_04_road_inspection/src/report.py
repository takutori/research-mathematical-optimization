"""1日の点検の順路の表と、地図の図を作る。"""

import math
from collections import Counter

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import ROOT, all_roads, audit, by_hand, read_data, route, solve

HALO = [withStroke(linewidth=3.5, foreground="white")]
PLAN = ("最適な点検の順路（毎日の重点点検）", "output/optimal_plan.png")
INSPECT, EXTRA, PLAIN = "#2a78d6", "#eb6834", "#cfd5db"


def leg_rows(data, legs):
    """1行が1本の道の順路の表にする。

    Parameters
    ----------
    data : Data
        入力。
    legs : list of tuple
        solver.route の戻り値。

    Returns
    -------
    pandas.DataFrame
        順番、出る場所、着く場所、点検か通り抜けか、長さ、着く時刻（出発からの分）。
    """
    rows, clock = [], 0.0
    for k, (a, b, e, inspect) in enumerate(legs, 1):
        meters = data.roads[e].meters
        clock += data.minutes(meters, 0) if inspect else data.minutes(0, meters)
        rows.append(
            {
                "order": k,
                "from": data.places[a][0],
                "to": data.places[b][0],
                "action": "点検" if inspect else "通り抜け",
                "meters": meters,
                "arrive_minutes": round(clock, 1),
            }
        )
    return pd.DataFrame(rows)


def summary(data, legs):
    """案の、点検する本数と距離、余分な走行、所要時間をまとめる。"""
    extra, minutes, problems = audit(data, legs)
    done = [e for _, _, e, inspect in legs if inspect]
    return {
        "inspected": len(done),
        "inspect_m": sum(data.roads[e].meters for e in done),
        "extra_m": extra,
        "minutes": round(minutes, 1),
        "problems": "、".join(problems),
    }


def plan_picture(data, legs, path, title):
    """一つの順路を、道路網の上に、通る順の番号と向きを付けて描く。

    Parameters
    ----------
    data : Data
        入力。
    legs : list of tuple
        solver.route の戻り値。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(13.5, 10.5))
    spots = [(x, y) for _, x, y in data.places]
    for r in data.roads:
        style = {"color": PLAIN, "lw": 5} if r.open else {"color": "#c0392b", "lw": 2, "ls": ":"}
        ax.plot(
            *zip(spots[r.a], spots[r.b], strict=True), zorder=1, solid_capstyle="round", **style
        )
    seen = Counter()
    for k, (a, b, e, inspect) in enumerate(legs, 1):
        (x1, y1), (x2, y2) = spots[a], spots[b]
        far = math.dist(spots[a], spots[b])
        ux, uy = (x2 - x1) / far, (y2 - y1) / far
        # 進む向きの左側に寄せる。同じ向きに2回通るときは、さらに外へずらす。
        shift = 0.085 + 0.15 * seen[a, b]
        seen[a, b] += 1
        ox, oy = -uy * shift, ux * shift
        color = INSPECT if inspect else EXTRA
        ax.annotate(
            "",
            (x2 - 0.2 * ux + ox, y2 - 0.2 * uy + oy),
            (x1 + 0.2 * ux + ox, y1 + 0.2 * uy + oy),
            arrowprops={
                "arrowstyle": "-|>",
                "color": color,
                "lw": 3 if inspect else 1.9,
                "ls": "-" if inspect else (0, (4, 2)),
                "shrinkA": 0,
                "shrinkB": 0,
            },
            zorder=2,
        )
        # 往復の番号が重ならないように、進む向きの手前寄りに置く。
        ax.text(
            x1 + 0.42 * (x2 - x1) + ox * 1.5,
            y1 + 0.42 * (y2 - y1) + oy * 1.5,
            str(k),
            ha="center",
            va="center",
            fontsize=10,
            color="white",
            bbox={"boxstyle": "circle,pad=0.22", "fc": color, "ec": "white", "lw": 1},
            zorder=4,
        )
    for i, (name, x, y) in enumerate(data.places):
        office = i == data.office
        color = draw.INK if office else "white"
        edge = draw.INK if office else "#7b8794"
        ax.scatter([x], [y], s=190 if office else 90, color=color, ec=edge, lw=1.5, zorder=3)
        text = f"{name}（出発・帰着）" if office else name
        # 端の場所は左に、事務所は右下に名前を置き、矢印と重ならないようにする。
        left = x < 0.6
        ax.text(
            x - 0.15 if left else x + 0.13,
            y - 0.32 if office else y + 0.13,
            text,
            ha="right" if left else "left",
            fontsize=12.5 if office else 11,
            fontweight="bold" if office else "normal",
            color=draw.INK,
            path_effects=HALO,
            zorder=5,
        )
    row = summary(data, legs)
    ax.set_title(
        f"{title}\n点検{row['inspected']}本・{row['inspect_m'] / 1000:.2f}km、"
        f"余分な走行{row['extra_m'] / 1000:.2f}km、所要{row['minutes']:.1f}分",
        loc="left",
        fontsize=16,
        color=draw.INK,
    )
    handles = [
        Line2D([], [], color=INSPECT, lw=3, label="点検しながら走る（必ず通る道）"),
        Line2D([], [], color=EXTRA, lw=1.9, ls="--", label="余分に走る（通り抜けるだけ）"),
        Line2D([], [], color=PLAIN, lw=5, label="道"),
    ]
    ax.legend(
        handles=handles,
        ncols=3,
        frameon=False,
        loc="upper left",
        bbox_to_anchor=(0, 0),
        fontsize=12,
    )
    ax.set_aspect("equal")
    ax.margins(0.06)
    ax.axis("off")
    draw.save(fig, path)


def main():
    """重点点検と全線点検を解き、明細と図を output/ に保存する。"""
    daily = read_data()
    whole = all_roads(daily)
    legs, rows, images = {}, [], []
    names = {"毎日の重点点検": daily, "月1回の全線点検": whole}
    for name, data in names.items():
        found = solve(data)
        legs[name] = route(data, found.inspected, found.extra)
        rows.append({"case": name, "plan": "今のやり方"} | summary(data, by_hand(data)))
        rows.append({"case": name, "plan": "提案"} | summary(data, legs[name]))
    first, second = names
    leg_rows(daily, legs[first]).to_csv(
        ROOT / "output/route_daily.csv", index=False, encoding="utf-8-sig"
    )
    leg_rows(whole, legs[second]).to_csv(
        ROOT / "output/route_all.csv", index=False, encoding="utf-8-sig"
    )
    for title, data, path, heading in (
        ("道路点検の順路の最適解（毎日の重点点検）", daily, PLAN[1], PLAN[0]),
        (
            "道路点検の順路の最適解（月1回の全線点検）",
            whole,
            "output/all_roads_plan.png",
            "最適な点検の順路（月1回の全線点検）",
        ),
    ):
        plan_picture(data, legs[first if data is daily else second], ROOT / path, title)
        images.append((heading, ROOT / path))
    both = pd.DataFrame(rows)
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    tiles = [
        (
            f"{name}の余分な走行",
            f"{both['extra_m'][2 * k] / 1000:.1f} → {both['extra_m'][2 * k + 1] / 1000:.1f} km",
        )
        for k, name in enumerate(names)
    ]
    tables = {f"{n}の順路": leg_rows(d, legs[n]) for n, d in names.items()} | {"比較": both}
    charts.export(ROOT / "output/optimal_plan.html", "道路点検の順路", tiles, {}, tables, images)


if __name__ == "__main__":
    main()
