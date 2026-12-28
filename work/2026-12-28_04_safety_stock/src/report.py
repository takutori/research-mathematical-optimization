"""どの工程に何日分を持つかの明細と、工程の流れの図を作る。"""

import math

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .solver import ROOT, audit, current_rule, read_data, solve

GREEN, PALE, LINE = "#1baf7a", "#eef6f2", "#9aa5b1"


def plans_of(data):
    """今の持ち方と提案を求める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict of str to tuple
        案の名前から (棚を作る工程, 備える日数) への対応。
    """
    best = solve(data)
    return {"今の持ち方": current_rule(data), "提案": (best.shelves, best.cover)}


def plan_rows(data, plans):
    """案ごとに、製品と工程の組ごとの持ち方を表にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        plans_of の戻り値。

    Returns
    -------
    pandas.DataFrame
        1行が、一つの案の、一つの製品と工程の組。
    """
    return pd.DataFrame(
        {
            "plan": name,
            "product": p,
            "stage": i,
            "shelf": int(i in shelves),
            "cover_days": int(cover[p, i]),
            "stock_pcs": round(data.stock(p, cover[p, i]), 1),
            "volume_l": round(data.products[p].volume * data.stock(p, cover[p, i]), 1),
            "holding_yen": round(data.holding[p, i] * data.stock(p, cover[p, i])),
        }
        for name, (shelves, cover) in plans.items()
        for p in data.products
        for i in data.stages
    )


def picture(data, plans, path):
    """工程の流れの上に、備える日数を丸の大きさで描く。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        plans_of の戻り値。
    path : pathlib.Path
        保存先。
    """
    draw.canvas(1, 1)
    plt.close()
    names = list(reversed(data.stages))
    fig, axes = plt.subplots(len(plans), 1, figsize=(13, 5.2 * len(plans)))
    for ax, (name, (shelves, cover)) in zip(axes, plans.items(), strict=True):
        found = audit(data, shelves, cover)
        rows = len(data.products)
        ax.set(xlim=(-1.25, len(names) + 0.35), ylim=(-1.05, rows + 0.55))
        ax.axis("off")
        title = f"{name}：月{found['value'] / 1e4:.1f}万円"
        title += f"（棚 {found['shelf'] / 1e4:.1f}万円、在庫 {found['stock'] / 1e4:.1f}万円）"
        ax.set_title(title, loc="left", fontsize=15, color=draw.INK)
        for n, i in enumerate(names):
            used = i in shelves
            if used:
                ax.axvspan(n - 0.42, n + 0.42, 0.02, 0.98, color=PALE, zorder=0)
            color = draw.INK if used else "#8a949e"
            ax.text(n, rows - 0.02, i, ha="center", fontsize=13, color=color, weight="bold")
            stage = data.stages[i]
            note = f"{found['load'][i]:,.0f} / {stage.capacity:,.0f} L" if used else "棚なし"
            if not stage.allowed:
                note = "置けない"
            ax.text(n, -0.88, note, ha="center", fontsize=11, color=color)
        for m, p in enumerate(data.products):
            y = rows - 1 - m
            ax.plot([-0.5, len(names) - 0.42], [y, y], color=LINE, lw=1.6, zorder=1)
            ax.text(-0.6, y, p, ha="right", va="center", fontsize=13, color=draw.INK)
            text = f"お客さんへ\n{found['lead'][p]:.0f}日"
            ax.text(len(names) - 0.35, y, text, va="center", fontsize=11, color=draw.INK)
            for n, i in enumerate(names):
                x = cover[p, i]
                size = 200 + 75 * x if x else 40
                face = GREEN if x else "#ffffff"
                ax.scatter(n, y, s=size, color=face, edgecolor=GREEN if x else LINE, zorder=3)
                if x:
                    ax.text(n, y, f"{x:.0f}日", ha="center", va="center", fontsize=10, zorder=4)
                pieces = data.stock(p, x)
                if x:
                    drop = 0.06 + math.sqrt(size) / 120
                    text = f"{pieces:.0f}個"
                    ax.text(n, y - drop, text, ha="center", va="top", fontsize=9, color="#555555")
    note = "左が素材、右がお客さん。緑の丸は、そこで何日分の変動に備えるか。下の数字は、棚に入れる量と容量。"
    fig.text(0.02, 0.01, note, fontsize=11)
    fig.tight_layout(rect=(0, 0.03, 1, 1), h_pad=2)
    draw.save(fig, path)


def cover_chart(data, name, cover):
    """製品と工程ごとの、備える日数を色で示す。"""
    names = list(reversed(data.stages))
    table = pd.DataFrame(
        [[cover[p, i] for i in names] for p in data.products],
        index=list(data.products),
        columns=names,
    )
    fig = charts.heatmap(
        f"{name}：備える日数", "工程（右ほど、お客さんに近い）", "", table, "日", ".0f"
    )
    fig.update_yaxes(autorange="reversed")
    return fig


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    plans = plans_of(data)
    rows = plan_rows(data, plans)
    rows.to_csv(ROOT / "output/plans.csv", index=False, encoding="utf-8-sig")
    picture(data, plans, ROOT / "output/optimal_plan.png")
    costs = {name: audit(data, *plan) for name, plan in plans.items()}
    now, best = costs["今の持ち方"], costs["提案"]
    parts = charts.grouped(
        "費用の内訳",
        "1か月の費用（万円）",
        list(plans),
        {
            "棚": [c["shelf"] / 1e4 for c in costs.values()],
            "在庫": [c["stock"] / 1e4 for c in costs.values()],
        },
        "万円",
    )
    tiles = [
        ("1か月の費用", f"{best['value'] / 1e4:.1f} 万円"),
        ("今の持ち方より", f"{1 - best['value'] / now['value']:.0%} 減"),
        ("棚を作る工程", "・".join(plans["提案"][0])),
        ("最適の保証", "あり"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "安全在庫の置き場所",
        tiles,
        {
            "どこに何日分持つか": [cover_chart(data, n, c) for n, (_, c) in plans.items()],
            "費用": [parts],
        },
        {"明細": rows},
    )


if __name__ == "__main__":
    main()
