"""車ごとの順路の表と、地図の図を作る。"""

import math
from collections import Counter

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import ROOT, audit, by_hand, minutes, read_data, route, solve

HALO = [withStroke(linewidth=3.5, foreground="white")]
PLAN = ("最適な収集の計画（基本条件）", "output/optimal_plan.png")
COLORS = ("#2a78d6", "#d9541e", "#12875a", "#8a4bb5", "#a3790b", "#5b6670")
PLAIN = "#dfe3e8"


def leg_rows(data, plan):
    """1行が1本の道の、車ごとの順路の表にする。

    Parameters
    ----------
    data : Data
        入力。
    plan : sequence of list
        車ごとの、solver.route の戻り値。

    Returns
    -------
    pandas.DataFrame
        車、順番、出る場所、着く場所、収集か空走行か、長さ、量、積んだ量の累計。
    """
    rows = []
    for number, legs in enumerate(plan, 1):
        load = 0
        for k, (a, b, e, collect) in enumerate(legs, 1):
            r = data.roads[e]
            load += r.kg if collect else 0
            rows.append(
                {
                    "truck": number,
                    "order": k,
                    "from": data.places[a][0],
                    "to": data.places[b][0],
                    "action": "収集" if collect else "空走行",
                    "meters": r.meters,
                    "waste_kg": r.kg if collect else 0,
                    "load_kg": load,
                }
            )
    return pd.DataFrame(rows)


def truck_rows(data, plan):
    """1行が1台の、集める道の数、量、空走行、所要時間の表にする。"""
    rows = []
    for number, legs in enumerate(plan, 1):
        done = [e for _, _, e, collect in legs if collect]
        rows.append(
            {
                "truck": number,
                "roads": len(done),
                "load_kg": sum(data.roads[e].kg for e in done),
                "empty_m": sum(data.roads[e].meters for _, _, e, collect in legs if not collect),
                "minutes": round(minutes(data, legs)),
            }
        )
    return pd.DataFrame(rows)


def draw_roads(ax, data):
    """道路網と場所を薄く描く。ごみのある道には、量（kg）を書く。"""
    spots = [(x, y) for _, x, y in data.places]
    for r in data.roads:
        ax.plot(*zip(spots[r.a], spots[r.b], strict=True), color=PLAIN, lw=5, zorder=1)
    for i, (name, x, y) in enumerate(data.places):
        depot = i == data.depot
        ax.scatter(
            [x], [y], s=150 if depot else 45, color=draw.INK if depot else "#7b8794", zorder=5
        )
        ax.text(
            x,
            y + 0.13,
            name,
            ha="center",
            va="bottom",
            fontsize=11,
            fontweight="bold" if depot else "normal",
            color=draw.INK,
            path_effects=HALO,
            zorder=6,
        )
    ax.set_aspect("equal")
    ax.set(xlim=(-0.25, 5.6), ylim=(0.0, 3.2))
    ax.axis("off")


def draw_all(ax, data, plan):
    """どの車がどの道を集めるかを、色で描く。数字は量（kg）。"""
    draw_roads(ax, data)
    for color, legs in zip(COLORS, plan, strict=False):
        for a, b, e, collect in legs:
            if collect:
                (_, x1, y1), (_, x2, y2) = data.places[a], data.places[b]
                ax.plot([x1, x2], [y1, y2], color=color, lw=6, zorder=2, solid_capstyle="round")
                ax.text(
                    (x1 + x2) / 2,
                    (y1 + y2) / 2,
                    data.roads[e].kg,
                    ha="center",
                    va="center",
                    fontsize=9.5,
                    color="white",
                    bbox={"boxstyle": "round,pad=0.2", "fc": color, "ec": "white", "lw": 1},
                    zorder=4,
                )


def draw_truck(ax, data, legs, color):
    """1台の順路を、通る順の番号と向きを付けて描く。"""
    draw_roads(ax, data)
    seen = Counter()
    for k, (a, b, _, collect) in enumerate(legs, 1):
        (_, x1, y1), (_, x2, y2) = data.places[a], data.places[b]
        far = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / far, (y2 - y1) / far
        # 進む向きの左側に寄せる。同じ向きに2回通るときは、さらに外へずらす。
        shift = 0.06 + 0.11 * seen[a, b]
        seen[a, b] += 1
        ox, oy = -uy * shift, ux * shift
        ax.annotate(
            "",
            (x2 - 0.1 * ux + ox, y2 - 0.1 * uy + oy),
            (x1 + 0.1 * ux + ox, y1 + 0.1 * uy + oy),
            arrowprops={
                "arrowstyle": "-|>",
                "color": color,
                "lw": 3.2 if collect else 1.6,
                "ls": "-" if collect else (0, (4, 2)),
                "shrinkA": 0,
                "shrinkB": 0,
            },
            zorder=2,
        )
        ax.text(
            x1 + 0.42 * (x2 - x1) + ox * 1.3,
            y1 + 0.42 * (y2 - y1) + oy * 1.3,
            str(k),
            ha="center",
            va="center",
            fontsize=8.5,
            color="white" if collect else color,
            bbox={
                "boxstyle": "circle,pad=0.2",
                "fc": color if collect else "white",
                "ec": "white" if collect else color,
                "lw": 1,
            },
            zorder=4,
        )


def plan_picture(data, plan, path, title):
    """一つの計画を、全体の図と、車ごとの順路の図に分けて、1枚に描く。

    Parameters
    ----------
    data : Data
        入力。
    plan : sequence of list
        車ごとの順路。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    plan = [legs for legs in plan if legs]
    height = math.ceil((len(plan) + 1) / 2)
    fig, axes = plt.subplots(height, 2, figsize=(18, 5.6 * height + 0.8))
    cells = axes.ravel()
    draw_all(cells[0], data, plan)
    cells[0].set_title("全体：色が受け持つ車、数字はごみの量（kg）", loc="left", fontsize=14)
    for row, legs, color, ax in zip(
        truck_rows(data, plan).itertuples(), plan, COLORS, cells[1:], strict=False
    ):
        draw_truck(ax, data, legs, color)
        text = (
            f"{row.truck}号車：{row.load_kg:,}kg、空走行{row.empty_m / 1000:.2f}km、{row.minutes}分"
        )
        ax.set_title(text, loc="left", fontsize=14, color=color)
    for ax in cells[len(plan) + 1 :]:
        ax.axis("off")
    empty = audit(data, plan)[0]
    fig.suptitle(
        f"{title}：{len(plan)}台、空走行の合計{empty / 1000:.2f}km",
        x=0.012,
        ha="left",
        fontsize=18,
        color=draw.INK,
    )
    handles = [
        Line2D([], [], color=draw.INK, lw=3.2, label="集めながら走る（番号は走る順）"),
        Line2D([], [], color=draw.INK, lw=1.6, ls="--", label="空走行（通り抜けるだけ）"),
        Line2D([], [], color=PLAIN, lw=5, label="道"),
    ]
    fig.legend(handles=handles, ncols=3, frameon=False, loc="lower left", fontsize=13)
    fig.tight_layout(rect=(0, 0.035, 1, 0.97))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found, hand = solve(data), by_hand(data)
    plan = [route(data, *p) for p in found.plans]
    leg_rows(data, plan).to_csv(ROOT / "output/routes.csv", index=False, encoding="utf-8-sig")
    old_path = ROOT / "output/current_plan.png"
    plan_picture(data, plan, ROOT / PLAN[1], "ごみ収集の分担と順路の最適解（基本条件）")
    plan_picture(data, hand, old_path, "今のやり方でのごみ収集（基本条件）")
    both = pd.concat(
        [
            truck_rows(data, p).assign(plan=name)
            for name, p in (("今のやり方", hand), ("提案", plan))
        ]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    old, new = (both[both["plan"] == name] for name in ("今のやり方", "提案"))
    tiles = [
        (
            "空走行の合計",
            f"{old['empty_m'].sum() / 1000:.1f} → {new['empty_m'].sum() / 1000:.1f} km",
        ),
        ("車の台数", f"{len(old)} → {len(new)} 台"),
        ("一番長い車", f"{old['minutes'].max()} → {new['minutes'].max()} 分"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "ごみ収集の分担と順路",
        tiles,
        {},
        {
            "提案の順路": leg_rows(data, plan),
            "今のやり方の順路": leg_rows(data, hand),
            "比較": both,
        },
        [(PLAN[0], ROOT / PLAN[1]), ("今のやり方", old_path)],
    )


if __name__ == "__main__":
    main()
