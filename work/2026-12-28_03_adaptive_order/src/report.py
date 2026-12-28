"""納品の曜日と発注のルールの明細と、在庫の動きの図を作る。"""

from dataclasses import replace

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .simulate import NOW_DAYS, Adaptive, Current, cost, run
from .solver import DAYS, ROOT, WEEK, read_data, scenarios, solve

# 計画に使う記録の終わり（週の番号）と、確かめる週の数。
PLAN_WEEK, TEST_WEEKS = 78, 26
# 図に描く例で、仕入れが止まる日を決める乱数の種。
SHOW_SEED = 1
# 計画での不足の上限。1つ目が入力どおり、2つ目は使っていない期間でも3%に近づけるための厳しい値。
CAPS = {"提案A 費用を優先（不足3%で計画）": 0.03, "提案B 不足を優先（不足1%で計画）": 0.01}


def base_plan(lags=1):
    """基本条件の計画を求める。

    Parameters
    ----------
    lags : int
        さかのぼる日数。

    Returns
    -------
    tuple
        需要の記録、条件、シナリオ、求解の結果。
    """
    demand, settings = read_data()
    futures = scenarios(demand, PLAN_WEEK, settings)
    return demand, settings, futures, solve(futures, settings, lags)


def example():
    """今のやり方と二つの提案を、計画に使っていない期間で進める。

    Returns
    -------
    tuple
        条件、提案の名前から求解の結果への対応、進め方の名前から (日ごとの記録, 納品の曜日) への対応。
    """
    demand, s, futures, _ = base_plan()
    policies, plans = {"今のやり方": (Current(), NOW_DAYS)}, {}
    for name, cap in CAPS.items():
        strict = replace(s, rate=cap)
        found = plans[name] = solve(futures, strict, 1)
        days = found.rule.days
        policies[name] = (Adaptive(demand, strict, days, found.start), days)
    logs = {
        name: (run(demand, s, policy, PLAN_WEEK, TEST_WEEKS, SHOW_SEED), used)
        for name, (policy, used) in policies.items()
    }
    return s, plans, logs


def rule_text(rule, k):
    """曜日 k のルールを、担当者が読める式にする。"""
    parts = [f"{rule.base[k]:.0f}"]
    for (a, j), v in sorted(rule.slope.items()):
        if a == k:
            day = "前日" if j == 1 else f"{j}日前"
            parts.append(f"{'＋' if v >= 0 else '−'} {abs(v):.2f}×{day}の需要")
    return " ".join(parts)


def picture(logs, path):
    """進め方ごとに、3週間の需要・納品・在庫の動きを上下に並べて描く。

    Parameters
    ----------
    logs : dict of str to tuple
        example の戻り値の3番目。
    path : pathlib.Path
        保存先。
    """
    draw.canvas(1, 1)
    plt.close()
    any_log = next(iter(logs.values()))[0]
    stopped = [n for n, v in enumerate(any_log["open"]) if not v]
    first = max(0, (stopped[0] // WEEK - 1) * WEEK) if stopped else 0
    fig, axes = plt.subplots(len(logs), 1, figsize=(13, 4 * len(logs)), sharex=True, sharey=True)
    for ax, (name, (log, _)) in zip(axes, logs.items(), strict=True):
        part = log.iloc[first : first + 3 * WEEK].reset_index(drop=True)
        for n in part.index[part["open"] == 0]:
            ax.axvspan(n - 0.5, n + 0.5, color="#f3d9cf", zorder=0)
        ax.bar(part.index - 0.2, part["arrived"], 0.38, color="#2a78d6", label="届いた量", zorder=2)
        ax.bar(part.index + 0.2, part["demand"], 0.38, color="#c3c9d0", label="需要", zorder=2)
        level = part["stock"] - part["short"]
        ax.plot(level, color="#0e8f62", lw=2.4, marker="o", label="1日の終わりの在庫", zorder=3)
        ax.axhline(0, color="#444444", lw=0.8)
        for n, row in part.iterrows():
            marks = {"ha": "center", "textcoords": "offset points"}
            if row["short"] > 0:
                text = f"{row['short']:.0f}不足"
                ax.annotate(text, (n, level[n]), (0, -17), color="#b3401a", fontsize=11, **marks)
            if row["arrived"] > 0:
                text = f"{row['arrived']:.0f}"
                spot = (n - 0.2, row["arrived"])
                ax.annotate(text, spot, (0, 3), color="#1b5ca8", fontsize=10, **marks)
        ax.set_title(name, loc="left", fontsize=14, color=draw.INK)
        ax.set_ylabel("ケース")
        ax.margins(y=0.14)
        ax.spines[["top", "right"]].set_visible(False)
    axes[-1].set_xticks(range(3 * WEEK), list(DAYS) * 3)
    axes[0].legend(ncol=3, frameon=False, loc="upper right")
    note = "色の付いた日は、仕入れが止まっている。その間に頼んだ量は、再開した日にまとめて届く。"
    fig.text(0.01, 0.008, note, fontsize=11)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    draw.save(fig, path)


def movement(name, log):
    """一つの進め方の、確かめた期間すべての在庫の動きを、画面用の図にする。"""
    title = f"{name}：1日の終わりの在庫と、届いた量"
    fig = charts.base(title, "営業日（横にドラッグして拡大）", "ケース", 420)
    days = [f"{w + 1}週目 {d}曜" for w, d in zip(log["week"], log["weekday"], strict=True)]
    tip = "%{customdata}<br>%{y}ケース<extra></extra>"
    fig.add_bar(
        x=list(log.index),
        y=log["arrived"],
        name="届いた量",
        marker={"color": "#a9c9ef"},
        customdata=days,
        hovertemplate=tip,
    )
    fig.add_scatter(
        x=list(log.index),
        y=log["stock"] - log["short"],
        name="在庫（0より下は、待たせている量）",
        mode="lines",
        line={"color": charts.AQUA, "width": 2},
        customdata=days,
        hovertemplate=tip,
    )
    for n in log.index[log["open"] == 0]:
        fig.add_vrect(x0=n - 0.5, x1=n + 0.5, fillcolor="#eb6834", opacity=0.18, line_width=0)
    return fig


def levels(name, rule):
    """前日の需要から、補充する水準がどう変わるかを描く。さかのぼる日数が1日のときに使う。"""
    x = list(range(0, 121, 10))
    series = {f"{DAYS[k]}曜": (x, [rule.value(k, [d]) for d in x]) for k in rule.days[:3]}
    return charts.lines(
        f"{name}：前日の需要が多いほど、高い水準まで補充する",
        "前日の需要（ケース）",
        "補充する水準（ケース）",
        series,
        "ケース",
    )


def rule_rows(plans):
    """曜日ごとのルールを表にする。1行が、一つの提案の、納品する曜日の一つ。"""
    return pd.DataFrame(
        {
            "plan": name,
            "weekday": DAYS[k],
            "base_case": round(rule.base[k], 1),
            **{f"slope_{j}": round(v, 3) for (a, j), v in rule.slope.items() if a == k},
            "text": rule_text(rule, k),
        }
        for name, rule in ((name, found.rule) for name, found in plans.items())
        for k in rule.days
    )


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    s, plans, logs = example()
    rule_rows(plans).to_csv(ROOT / "output/rule.csv", index=False, encoding="utf-8-sig")
    table = pd.concat([log.assign(plan=name) for name, (log, _) in logs.items()])
    table.to_csv(ROOT / "output/daily.csv", index=False, encoding="utf-8-sig")
    picture(logs, ROOT / "output/optimal_plan.png")
    costs = {name: cost(log, s, days) for name, (log, days) in logs.items()}
    parts = charts.grouped(
        "この例での、1週間の費用の内訳",
        "円/週",
        list(costs),
        {k: [c[k] for c in costs.values()] for k in ("保管", "品切れ", "納品")},
        "円",
    )
    rule = next(iter(plans.values())).rule
    tiles = [("納品する曜日", "・".join(DAYS[k] for k in rule.days))]
    tiles += [(f"提案A：{DAYS[k]}曜に戻す水準", rule_text(rule, k)) for k in rule.days]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "納品の曜日と発注のルール",
        tiles,
        {
            "ルール": [levels(name, found.rule) for name, found in plans.items()],
            "在庫の動き": [movement(name, log) for name, (log, _) in logs.items()],
            "費用": [parts],
        },
        {"日ごとの記録": table},
    )


if __name__ == "__main__":
    main()
