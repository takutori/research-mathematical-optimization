"""運行計画の明細と、バスごとの時刻表の図を作る。"""

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Patch, Rectangle

from . import charts, draw
from .solver import (
    KINDS,
    ROOT,
    apart,
    audit,
    by_hand,
    clock,
    read_data,
    solve,
    timeline,
)

PLAN = ("最適な運行計画（基本条件）", "output/optimal_plan.png")
LARGE, SMALL, RED = "#2a5fa8", "#8fbdf0", "#c62f1d"


def labels(buses):
    """「大型1」「中型1」のように、車種ごとの番号を付ける。"""
    count, names = [0, 0], []
    for bus in buses:
        count[bus.kind] += 1
        names.append(f"{KINDS[bus.kind]}{count[bus.kind]}")
    return names


def plan_rows(data, buses):
    """1行が、1本の便の明細にする。

    Returns
    -------
    pandas.DataFrame
        バス、便、出発と到着の時刻と場所、必要な車種、着く前の空車の移動（分）、
        次の便までの余裕（分。準備と移動を除く）。
    """
    rows = []
    for name, bus in zip(labels(buses), buses, strict=True):
        for k, i in enumerate(bus.trips):
            t = data.trips[i]
            here = data.trips[bus.trips[k - 1]].dest if k else 0
            row = {"bus": name, "trip": t.name, "start": clock(t.start), "end": clock(t.end)}
            row |= {"origin": data.places[t.origin][0], "dest": data.places[t.dest][0]}
            row |= {"size": "大型" if t.large else "どちらでも"}
            row["empty_before"] = data.travel[here][t.origin]
            if k + 1 < len(bus.trips):
                after = data.trips[bus.trips[k + 1]]
                gap = after.start - t.end - data.ready - data.travel[t.dest][after.origin]
                row["slack_after"] = str(gap)
            else:
                row["slack_after"] = ""
            rows.append(row)
    return pd.DataFrame(rows)


def summary(data, buses):
    """案の、台数・空車の移動・違反の数をまとめる。"""
    empty, problems = audit(data, buses)
    row = {"buses": len(buses)}
    row |= {kind: sum(b.kind == h for b in buses) for h, kind in enumerate(KINDS)}
    return row | {"empty": empty, "problems": len(problems)}


def plan_picture(data, buses, path, title):
    """バスを行、時刻を横軸にして、便・準備・空車の移動を1枚に描く。

    どの2つも同じバスではできない便の組を、赤い枠で示す。

    Parameters
    ----------
    data : Data
        入力。
    buses : sequence of Bus
        1台ごとの仕事。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    proof = apart(data)
    fig, ax = plt.subplots(figsize=(20, 2.6 + 1.15 * len(buses)))
    for row, bus in enumerate(buses):
        for kind, i, begin, end in timeline(data, bus)[0]:
            if kind == "回送" and end > begin:
                ax.barh(row, end - begin, 0.16, begin, color="#e39a3b", zorder=2)
                text = f"{end - begin}"
                ax.text((begin + end) / 2, row + 0.2, text, ha="center", va="center", fontsize=8.5)
            elif kind == "準備":
                ax.barh(row, end - begin, 0.16, begin, color="#c9ced4", zorder=2)
            elif kind == "便":
                t = data.trips[i]
                ax.barh(row, end - begin, 0.62, begin, color=LARGE if t.large else SMALL, zorder=3)
                if i in proof:
                    spot = (begin, row - 0.31)
                    edge = Rectangle(spot, end - begin, 0.62, fc="none", ec=RED, lw=3.2, zorder=5)
                    ax.add_patch(edge)
                ink = "white" if t.large else draw.INK
                name = t.name.replace("の", "の\n") if len(t.name) > 4 else t.name
                style = {"ha": "center", "va": "center", "zorder": 6, "linespacing": 1.15}
                ax.text((begin + end) / 2, row, name, color=ink, fontsize=9.5, **style)
                ax.text(begin, row - 0.35, clock(begin), ha="left", va="bottom", fontsize=8)
                places = f"{data.places[t.origin][0]}→{data.places[t.dest][0]}"
                spot = ((begin + end) / 2, row + 0.35)
                ax.text(*spot, places, ha="center", va="top", fontsize=7.5, color="#5c6b7a")
    ax.set_yticks(range(len(buses)), labels(buses), fontsize=13)
    ax.set(ylim=(len(buses) - 0.4, -0.75))
    first = min(t.start for t in data.trips) // 60 - 1
    last = -(-max(t.end for t in data.trips) // 60) + 1
    hours = range(first, last + 1)
    ax.set_xticks([60 * h for h in hours], [f"{h}時" for h in hours])
    ax.set(xlim=(60 * first, 60 * last))
    ax.grid(axis="x", color="#e7e7e7", lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0)
    row = summary(data, buses)
    text = f"{title}：{row['buses']}台、空車の移動{row['empty']}分"
    fig.suptitle(text, x=0.012, ha="left", fontsize=17, color=draw.INK)
    parts = [
        Patch(fc=LARGE, label="大型が要る便"),
        Patch(fc=SMALL, label="中型でもよい便"),
        Patch(fc="#e39a3b", label="空車の移動（数字は分）"),
        Patch(fc="#c9ced4", label="準備"),
        Patch(fc="none", ec=RED, lw=3, label=f"どの2つも同じバスではできない{len(proof)}便"),
    ]
    style = {"loc": "lower left", "bbox_to_anchor": (0, 1.0), "ncol": 5, "frameon": False}
    ax.legend(handles=parts, fontsize=12, **style)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found, now = solve(data), by_hand(data)
    rows = plan_rows(data, found.buses)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    plan_picture(data, found.buses, ROOT / PLAN[1], "貸切バスの運行計画の最適解（基本条件）")
    old_path = ROOT / "output/current_plan.png"
    plan_picture(data, now, old_path, "今のやり方での貸切バスの運行（基本条件）")
    both = pd.DataFrame(
        [
            {"plan": "今のやり方"} | summary(data, now),
            {"plan": "提案"} | summary(data, found.buses),
        ]
    )
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    old, new = both.iloc[0], both.iloc[1]
    tiles = [
        ("バス", f"{old['buses']} → {new['buses']} 台"),
        ("空車の移動", f"{old['empty']} → {new['empty']} 分"),
        ("これ以上減らせない証拠", f"{len(apart(data))} 便"),
    ]
    tables = {"提案の明細": rows, "今のやり方の明細": plan_rows(data, now), "比較": both}
    images = [(PLAN[0], ROOT / PLAN[1]), ("今のやり方", old_path)]
    path = ROOT / "output/optimal_plan.html"
    charts.export(path, "貸切バスの運行計画", tiles, {}, tables, images)


if __name__ == "__main__":
    main()
