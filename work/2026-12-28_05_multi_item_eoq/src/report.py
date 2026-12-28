"""品目ごとの発注の予定表と、倉庫の埋まり方の図を作る。"""

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .solver import ROOT, audit, current_rule, read_data, solve

# 届く週の印の色と、面積の大きい品目の色。残りの品目は、まとめて灰色にする。
MARK = "#2a78d6"
COLORS = ("#2a78d6", "#1baf7a", "#eda100", "#4a3aa7", "#e34948")
REST = "#c3c9d0"


def plans_of(data):
    """今のやり方と提案を求める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict of str to dict
        案の名前から計画への対応。
    """
    return {"今のやり方": current_rule(data), "提案": solve(data).plan}


def plan_rows(data, plan):
    """品目ごとの予定を表にする。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        品目から (間隔, 最初に届く週) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの品目。best_cycle は、倉庫に限りがないときの間隔（実数）。
    """
    return pd.DataFrame(
        {
            "item": i,
            "cycle_weeks": t,
            "first_week": f + 1,
            "lot_box": data.items[i].demand * t,
            "best_cycle": round(data.items[i].best_cycle(), 2),
            "cost_yen": round(data.items[i].cost(t)),
        }
        for i, (t, f) in plan.items()
    )


def groups(data, plan):
    """倉庫を多く使う5品目と、残りに分けて、週ごとの床面積を並べる。"""
    space = audit(data, plan)["space"]
    big = sorted(data.items, key=lambda i: -data.items[i].size * data.items[i].demand)[:5]
    series = {i: [week[i] for week in space] for i in big}
    rest = [sum(v for i, v in week.items() if i not in big) for week in space]
    return series | {f"ほか{len(data.items) - len(big)}品目": rest}


def picture(data, plans, path):
    """上に届く週の予定表、下に週ごとの床面積を、案ごとに横に並べて描く。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        plans_of の戻り値。
    path : pathlib.Path
        保存先。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(
        2, len(plans), figsize=(15, 10), sharex=True, sharey="row", height_ratios=(1.25, 1)
    )
    names = list(data.items)
    for col, (name, plan) in enumerate(plans.items()):
        found, top, low = audit(data, plan), axes[0, col], axes[1, col]
        weeks = range(1, data.weeks + 1)
        for n, i in enumerate(names):
            cycle, first = plan[i]
            when = [w for w in weeks if (w - 1) % cycle == first]
            top.plot([0.5, data.weeks + 0.5], [n, n], color="#e6e9ed", lw=1, zorder=0)
            top.scatter(when, [n] * len(when), s=250, color=MARK, zorder=2)
            for w in when:
                text = data.items[i].demand * cycle
                top.text(w, n, text, ha="center", va="center", color="white", fontsize=8, zorder=3)
        top.set_yticks(range(len(names)), names, fontsize=11)
        top.set_ylim(len(names) - 0.4, -0.6)
        title = f"{name}：週{found['value'] / 1e4:.2f}万円"
        top.set_title(title, loc="left", fontsize=15, color=draw.INK)
        base = [0.0] * data.weeks
        series = groups(data, plan)
        for color, (label, values) in zip((*COLORS, REST), series.items(), strict=True):
            values = (values * data.weeks)[: data.weeks]
            low.bar(weeks, values, 0.8, base, color=color, label=label, edgecolor="white")
            base = [a + b for a, b in zip(base, values, strict=True)]
        low.axhline(data.floor, color="#b3401a", lw=1.6)
        text, white = f"倉庫の広さ {data.floor:g} m²", {"color": "white", "pad": 1.5}
        low.text(0.45, data.floor + 1.8, text, color="#b3401a", fontsize=11, bbox=white)
        low.set_xticks(weeks, [f"{w}週" for w in weeks])
        for ax in (top, low):
            ax.spines[["top", "right"]].set_visible(False)
    axes[1, 0].set_ylabel("週の初めの床面積（m²）")
    handles, labels = axes[1, 0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=6, frameon=False, loc="lower center", fontsize=11)
    note = "上の丸は、その週に届くことを表す。丸の中は、届く箱の数。12週で一回りする。"
    fig.text(0.02, 0.035, note, fontsize=11)
    fig.tight_layout(rect=(0, 0.055, 1, 1))
    draw.save(fig, path)


def usage(data, plans):
    """案ごとに、週の初めの床面積と、倉庫の広さを比べる。"""
    weeks = [f"{w + 1}週" for w in range(data.weeks)]
    series = {}
    for name, plan in plans.items():
        totals = [sum(s.values()) for s in audit(data, plan)["space"]]
        series[name] = (totals * data.weeks)[: data.weeks]
    fig = charts.grouped("週の初めの床面積", "m²", weeks, series, "m²")
    fig.add_hline(y=data.floor, line_color="#b3401a", annotation_text="倉庫の広さ")
    return fig


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    plans = plans_of(data)
    rows = plan_rows(data, plans["提案"])
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    picture(data, plans, ROOT / "output/optimal_plan.png")
    costs = {name: audit(data, plan) for name, plan in plans.items()}
    now, best = costs["今のやり方"], costs["提案"]
    parts = charts.grouped(
        "費用の内訳",
        "1週間の費用（円）",
        list(plans),
        {
            "発注": [c["order"] for c in costs.values()],
            "保管": [c["holding"] for c in costs.values()],
        },
        "円",
    )
    tiles = [
        ("1週間の費用", f"{best['value']:,.0f} 円"),
        ("今のやり方より", f"{1 - best['value'] / now['value']:.0%} 減"),
        ("最大の床面積", f"{best['peak']:.1f} / {data.floor:g} m²"),
        ("1週間に届く品目", f"最大 {max(map(len, best['arrivals']))} 品目"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "品目ごとの発注の予定",
        tiles,
        {"倉庫の埋まり方": [usage(data, plans)], "費用": [parts]},
        {"品目ごとの予定": rows},
    )


if __name__ == "__main__":
    main()
