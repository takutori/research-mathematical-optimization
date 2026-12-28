"""日ごとの生産の予定表と、工程の時間、在庫の図を作る。"""

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .solver import ROOT, audit, read_data, solve, stagewise

COLORS = {"組立": "#2a78d6", "塗装": "#12805c", "プレス": "#a86400"}
SETUP = "#c3c9d0"
PLAN = ("最適な生産計画（基本条件）", "output/optimal_plan.png")


def plans_of(data):
    """今のやり方（工程ごとに決める）と、提案（全体で決める）を求める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict of str to dict
        案の名前から、(品目, 日) から個数への対応。
    """
    return {"今のやり方（工程ごと）": stagewise(data)[0], "提案（全体で決める）": solve(data).make}


def plan_rows(data, plan):
    """1行が一つの品目、列が日の、生産の予定表にする。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        (品目, 日) から個数への対応。

    Returns
    -------
    pandas.DataFrame
        日ごとの生産量（個）と、段取りの回数。
    """
    rows = []
    for p, v in data.items.items():
        days = {f"day{t + 1}": plan.get((p, t), 0) for t in range(data.days)}
        count = sum(n > 0 for n in days.values())
        rows.append({"item": p, "stage": v.stage} | days | {"setups": count})
    return pd.DataFrame(rows)


def schedule(ax, data, plan):
    """品目ごとに、作る日と個数を並べる。"""
    names = list(data.items)
    for n, p in enumerate(names):
        ax.plot([0.5, data.days + 0.5], [n, n], color="#e6e9ed", lw=1, zorder=0)
        for t in range(data.days):
            amount = plan.get((p, t), 0)
            if amount:
                shape = {"boxstyle": "round,pad=0.32", "ec": "none"}
                shape["fc"] = COLORS[data.items[p].stage]
                place = {"ha": "center", "va": "center", "fontsize": 10, "color": "white"}
                ax.text(t + 1, n, f"{amount:,}", bbox=shape, **place)
        if n and data.items[p].stage != data.items[names[n - 1]].stage:
            ax.axhline(n - 0.5, color="#9aa5b1", lw=1)
    ax.set_yticks(range(len(names)), names, fontsize=11)
    ax.set_ylim(len(names) - 0.4, -0.6)
    ax.set_xlim(0.4, data.days + 0.6)


def hours(ax, data, stage, work):
    """工程の、日ごとの作業時間と上限を描く。"""
    days = range(1, data.days + 1)
    run, prepare = zip(*work, strict=True)
    ax.bar(days, run, 0.7, color=COLORS[stage])
    ax.bar(days, prepare, 0.7, run, color=SETUP)
    for t, limit in zip(days, data.capacity[stage], strict=True):
        ax.plot([t - 0.45, t + 0.45], [limit, limit], color="#b3401a", lw=1.8)
    ax.set_ylim(0, 640)
    ax.text(0.5, 540, f"{stage}の作業時間", fontsize=11, color=draw.INK)
    ax.set_xticks(days, [f"{t}日" for t in days])


def picture(data, plans, path):
    """上に生産の予定表、下に工程ごとの作業時間を、案ごとに横に並べて描く。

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
    stages = list(data.capacity)
    shape = {"height_ratios": (3.6, *(1 for _ in stages)), "sharex": True, "sharey": "row"}
    fig, axes = plt.subplots(1 + len(stages), len(plans), figsize=(15, 12), **shape)
    for col, (name, plan) in enumerate(plans.items()):
        found = audit(data, plan)
        schedule(axes[0, col], data, plan)
        title = f"{name}：{found['value'] / 1e4:.1f}万円、段取り{len(plan)}回"
        axes[0, col].set_title(title, loc="left", fontsize=14, color=draw.INK)
        for ax, stage in zip(axes[1:, col], stages, strict=True):
            hours(ax, data, stage, found["work"][stage])
    for ax in axes.flat:
        ax.spines[["top", "right"]].set_visible(False)
    for ax in axes[1:, 0]:
        ax.set_ylabel("分")
    note = (
        "上の数字は、その日に作る個数。部品は、作った翌日から使える。"
        "　下の色は作る時間、灰色は段取りの時間、赤い線は1日の作業時間の上限。"
    )
    fig.text(0.02, 0.008, note, fontsize=11)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    draw.save(fig, path)


def blocks(ax, data, plan):
    """工程ごとの帯に、日ごとの仕事を、かかる時間の長さで並べる。1日の幅が480分に当たる。"""
    full = max(max(v) for v in data.capacity.values())
    stages = list(data.capacity)[::-1]
    for row, stage in enumerate(stages):
        for t, limit in enumerate(data.capacity[stage]):
            ax.barh(row, 0.96 * limit / full, 0.8, t + 0.52, color="#f1f3f5", zorder=0)
            left = t + 0.52
            for p, v in data.items.items():
                amount = plan.get((p, t), 0)
                if v.stage != stage or not amount:
                    continue
                prepare, run = (0.96 * n / full for n in (v.setup_minutes, v.minutes * amount))
                ax.barh(row, prepare, 0.8, left, color=SETUP)
                ax.barh(row, run, 0.8, left + prepare, color=COLORS[stage], ec="white", lw=1.5)
                name = p.removeprefix("塗装").replace("・", "\n")
                place = {"ha": "center", "va": "center", "fontsize": 10, "color": "white"}
                ax.text(left + prepare + run / 2, row, f"{name}\n{amount:,}", **place)
                left += prepare + run
    ax.set_yticks(range(len(stages)), stages, fontsize=14)
    ax.set_ylim(len(stages) - 0.5, -0.5)


def flow(ax, data, plan, stock, p):
    """製品の、作る量、出荷する量、日の終わりの残りを描く。"""
    days = range(1, data.days + 1)
    make = [plan.get((p, t), 0) for t in range(data.days)]
    series = (
        ("作る", make, COLORS["組立"]),
        ("出荷", data.demand[p], "#e07b39"),
        ("残り", stock[p], SETUP),
    )
    for k, (label, row, color) in enumerate(series):
        spot = [t + 0.27 * (k - 1) for t in days]
        ax.bar(spot, row, 0.25, color=color, label=label)
        for x, n in zip(spot, row, strict=True):
            if n:
                ax.text(x, n + 3, f"{n:,.0f}", ha="center", fontsize=9.5, color=draw.INK)
    ax.set_ylim(0, 165)
    ax.set_yticks([])
    ax.set_ylabel(p, rotation=0, ha="right", va="center", fontsize=13)


def plan_picture(data, plan, path):
    """一つの計画を、上に工程の予定、下に製品の作る量・出荷・残りとして、1枚に描く。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        (品目, 日) から個数への対応。
    path : pathlib.Path
        保存先。
    """
    draw.canvas(1, 1)
    plt.close()
    found, products = audit(data, plan), list(data.demand)
    shape = {"height_ratios": (5, *(1.15 for _ in products)), "sharex": True}
    fig, axes = plt.subplots(1 + len(products), 1, figsize=(19, 13.5), **shape)
    blocks(axes[0], data, plan)
    for ax, p in zip(axes[1:], products, strict=True):
        flow(ax, data, plan, found["stock"], p)
    for ax in axes:
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(length=0)
        for t in range(data.days + 1):
            ax.axvline(t + 0.5, color="#c9ced4", lw=0.8, zorder=0)
    axes[0].set_xlim(0.5, data.days + 0.5)
    axes[0].tick_params(labeltop=True)
    axes[0].set_xticks(
        range(1, data.days + 1), [f"{t}日目" for t in range(1, data.days + 1)], fontsize=13
    )
    title = f"スチール家具工場の、最適な10日間の生産計画（費用 {found['value']:,.0f}円、段取り{len(plan)}回）"
    fig.text(0.012, 0.975, title, fontsize=18, color=draw.INK)
    axes[0].set_title(
        "どの日に、何を、何個作るか（帯の長さが作業時間、数字が個数）\n", loc="left", fontsize=14
    )
    axes[1].set_title("製品の、作る量・出荷・日の終わりの残り（個）", loc="left", fontsize=14)
    axes[1].legend(frameon=False, ncols=3, loc="lower right", bbox_to_anchor=(1, 0.95), fontsize=12)
    note = (
        "濃い灰色は段取り、薄い灰色は空いている時間。塗装の6日目は点検で半日だけ。"
        "部品は、作った翌日から使える。1日の中の順番は決めていないので、並びは仮のもの。"
    )
    fig.text(0.012, 0.012, note, fontsize=12.5, color=draw.INK)
    fig.tight_layout(rect=(0, 0.03, 1, 0.965))
    draw.save(fig, path)


def stage_costs(data, plan):
    """工程ごとの費用を求める。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        (品目, 日) から個数への対応。

    Returns
    -------
    dict of str to tuple
        工程から、(段取りの費用, 保管の費用) への対応。
    """
    stock, rows = audit(data, plan)["stock"], {}
    for k in data.capacity:
        here = [p for p, v in data.items.items() if v.stage == k]
        setup = sum(data.items[p].setup_yen for p, _ in plan if p in here)
        rows[k] = (setup, sum(data.items[p].holding * sum(stock[p]) for p in here))
    return rows


def cost_chart(data, plans):
    """工程ごとの費用を、案ごとに比べる。"""
    return charts.grouped(
        "工程ごとの費用（段取りと保管の合計）",
        "10日間の費用（円）",
        list(data.capacity),
        {name: [sum(v) for v in stage_costs(data, plan).values()] for name, plan in plans.items()},
        "円",
    )


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    plans = plans_of(data)
    now, best = plans.values()
    rows = plan_rows(data, best)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    plan_picture(data, best, ROOT / PLAN[1])
    picture(data, plans, ROOT / "output/plan_comparison.png")
    split = pd.DataFrame(
        {"plan": name, "stage": k, "setup_yen": a, "holding_yen": b}
        for name, plan in plans.items()
        for k, (a, b) in stage_costs(data, plan).items()
    )
    split.to_csv(ROOT / "output/costs.csv", index=False, encoding="utf-8-sig")
    value, old = audit(data, best)["value"], audit(data, now)["value"]
    tiles = [
        ("10日間の費用", f"{value:,.0f} 円"),
        ("今のやり方より", f"{1 - value / old:.1%} 減"),
        ("段取り", f"{len(now)} → {len(best)} 回"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "部品から製品までの生産の予定",
        tiles,
        {"費用": [cost_chart(data, plans)]},
        {
            "提案の予定（個）": rows,
            "今のやり方の予定（個）": plan_rows(data, now),
            "費用の内訳": split,
        },
        [(PLAN[0], ROOT / PLAN[1]), ("今のやり方との比較", ROOT / "output/plan_comparison.png")],
    )


if __name__ == "__main__":
    main()
