"""切り方の指示書と、切り方の帯の図を作る。"""

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .solver import ROOT, first_fit, read_data, solve, trim, used

PLAN = ("最適な切り方（基本条件）", "output/optimal_plan.png")
COLORS = (
    "#1b4f8f",
    "#2a78d6",
    "#7fb2ea",
    "#a34a16",
    "#eb6834",
    "#f6b28f",
    "#0d6b4c",
    "#1baf7a",
    "#8ad9bb",
)


def plan_rows(data, plan):
    """1行が一つの切り方の指示書にする。

    Parameters
    ----------
    data : Data
        入力。
    plan : iterable of tuple
        (切り方, 回数) の並び。

    Returns
    -------
    pandas.DataFrame
        回数、注文ごとの本数、使う長さ、余り（mm）。
    """
    rows = []
    for k, (pattern, times) in enumerate(plan, 1):
        row = {"pattern": k, "times": times}
        row |= {o.name: t for o, t in zip(data.orders, pattern, strict=True)}
        row |= {"used_mm": used(data, pattern), "rest_mm": data.stock - used(data, pattern)}
        rows.append(row)
    return pd.DataFrame(rows)


def summary(data, plan):
    """案の、本数・切り方の種類・買う長さ・端材の割合をまとめる。"""
    bars = sum(times for _, times in plan)
    need = sum(o.length * o.count for o in data.orders)
    return {
        "bars": bars,
        "kinds": len(plan),
        "metres": bars * data.stock / 1000,
        "waste_percent": round(100 * (1 - need / (bars * data.stock)), 2),
    }


def plan_picture(data, plan, path, title):
    """切り方ごとに1本の帯を描き、回数と余りを添える。

    Parameters
    ----------
    data : Data
        入力。
    plan : sequence of tuple
        (切り方, 回数) の並び。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(16, 2.4 + 0.52 * len(plan)))
    for row, (pattern, times) in enumerate(plan):
        ax.barh(row, data.stock, 0.72, color="#e3e6ea", hatch="///", edgecolor="#b9c0c8", lw=0)
        at = 0
        for i, count in enumerate(pattern):
            for _ in range(count):
                length = data.orders[i].length
                ax.barh(row, length, 0.72, at, color=COLORS[i % 9], ec="white", lw=1.5, zorder=2)
                ink = "white" if i % 3 != 2 else draw.INK
                style = {"ha": "center", "va": "center", "fontsize": 10.5, "color": ink}
                ax.text(at + length / 2, row, f"{length:,}", zorder=3, **style)
                at += length + data.kerf
        style = {"va": "center", "fontsize": 12, "color": draw.INK}
        rest = data.stock - used(data, pattern)
        ax.text(-data.stock * 0.012, row, f"{times}回", ha="right", weight="bold", **style)
        ax.text(data.stock * 1.09, row, f"{rest:,}", ha="right", **style)
    head = {"fontsize": 11, "color": draw.INK, "va": "center"}
    ax.text(-data.stock * 0.012, -0.85, "回数", ha="right", **head)
    ax.text(data.stock * 1.09, -0.85, "余り（mm）", ha="right", **head)
    ax.set(xlim=(-data.stock * 0.06, data.stock * 1.1), ylim=(len(plan) - 0.4, -1.2))
    ticks = range(0, data.stock + 1, 1000)
    ax.set_xticks(ticks, [f"{t // 1000}m" for t in ticks])
    ax.set_yticks([])
    ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[i % 9]) for i in range(len(data.orders))]
    handles.append(plt.Rectangle((0, 0), 1, 1, fc="#e3e6ea", hatch="///", ec="#b9c0c8", lw=0))
    names = [f"{o.name}　{o.length:,}mm × {o.count}本" for o in data.orders] + ["余り"]
    ax.legend(
        handles, names, ncols=5, frameon=False, loc="upper left", bbox_to_anchor=(0.03, -0.06)
    )
    row = summary(data, plan)
    text = f"{title}：定尺{row['bars']}本、切り方{row['kinds']}種類、端材{row['waste_percent']}%"
    ax.set_title(text, loc="left", fontsize=17, color=draw.INK, pad=14)
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found = solve(data)
    now = trim(data, [(p, 1) for p in first_fit(data)])
    rows = plan_rows(data, found.plan)
    rows.to_csv(ROOT / "output/cutting_plan.csv", index=False, encoding="utf-8-sig")
    title = "カッティングストック（鉄筋の切り出し）の最適解・基本条件"
    plan_picture(data, found.plan, ROOT / PLAN[1], title)
    old_path = ROOT / "output/current_plan.png"
    old_title = "カッティングストック（鉄筋の切り出し）の今のやり方・基本条件"
    plan_picture(data, now, old_path, old_title)
    both = pd.DataFrame(
        [{"plan": "今のやり方"} | summary(data, now), {"plan": "提案"} | summary(data, found.plan)]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    names = ("main_lp", "lower_bound", "best_pattern_value", "patterns")
    steps = pd.DataFrame(found.history, columns=names)
    steps.insert(0, "round", range(1, len(steps) + 1))
    steps.to_csv(ROOT / "output/column_generation.csv", index=False, encoding="utf-8-sig")
    old, new = both.iloc[0], both.iloc[1]
    tiles = [
        ("使う定尺", f"{old['bars']} → {new['bars']} 本"),
        ("下界", f"{found.bound} 本（差 {found.gap}）"),
        ("端材", f"{old['waste_percent']} → {new['waste_percent']} %"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "鉄筋の切り出し（カッティングストック）の計画",
        tiles,
        {},
        {"切り方の指示書": rows, "今のやり方": plan_rows(data, now), "比較": both},
        [(PLAN[0], ROOT / PLAN[1]), ("今のやり方", old_path)],
    )


if __name__ == "__main__":
    main()
