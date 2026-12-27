"""現行ルールと提案の補修計画を比べる表と図を作る。"""

import csv

from plotly.subplots import make_subplots

from .evaluate import rule_plan
from .plot_evaluation import BLUE, GRID, INK, MUTED, ORANGE
from .solver import ROOT, audit, read_data, repairs, solve

# 残り年数の段階。5年以下は早期措置（III）、6〜15年は予防保全（II）とみなす。
SCALE = [
    [0, "#8a8a8a"],
    [0.05, "#8a8a8a"],
    [0.05, "#f9c9ad"],
    [0.275, "#f9c9ad"],
    [0.275, "#cce3fd"],
    [0.775, "#cce3fd"],
    [0.775, "#f4f4f4"],
    [1, "#f4f4f4"],
]
MARKS = {
    "予防補修": "予",
    "予防補修（夜間）": "予夜",
    "本格補修": "本",
    "本格補修（夜間）": "本夜",
    "新工法": "新",
}


def compare(bridges, works, limits):
    """現行ルールと提案の計画を作る。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    works : list of Work
        橋ごとの工法。
    limits : dict
        資源の上限。

    Returns
    -------
    dict of str to list
        案の名前ごとの（橋、年度、工法）の並び。計画できない案は含めない。
    """
    plans = {"現行ルール": rule_plan(bridges, works, limits)}
    found = solve(bridges, works, limits)
    if found.arcs:
        plans["提案"] = repairs(found)
    return plans


def rows(plans):
    """補修の明細を、1件1行の表にする。

    Parameters
    ----------
    plans : dict of str to list
        compare の戻り値。

    Returns
    -------
    list of dict
        案、年度、橋、工法、資源の使用量。
    """
    return [
        {
            "plan": name,
            "year": year,
            "bridge_id": bridge_id,
            "method": work.method,
            "cost_myen": work.cost_myen,
            "staff_days": work.staff_days,
            "closure_days": work.closure_days,
            "co2_t": work.co2_t,
        }
        for name, chosen in plans.items()
        for bridge_id, year, work in chosen
    ]


def history(bridges, chosen, years=10):
    """年度初めの残り年数を、橋ごとに並べる。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    chosen : list of tuple of (str, int, Work)
        橋、年度、工法。
    years : int
        計画年数。

    Returns
    -------
    list of list of int
        橋ごとの残り年数。0は通行止めで、以後は0のままとする。
    """
    plan = {(b, y): w for b, y, w in chosen}
    table = []
    for bridge in bridges:
        left, line = bridge.years_left, []
        for year in range(1, years + 1):
            line.append(left)
            work = plan.get((bridge.id, year))
            left = max(0, left - 1 + (work.gain_years if work else 0)) if left else 0
        table.append(line)
    return table


def plot(bridges, plans, limits, years=10):
    """橋ごとの残り年数と補修の年度、年度ごとの予算の使い方を描く。

    Parameters
    ----------
    bridges : list of Bridge
        対象の橋。
    plans : dict of str to list
        compare の戻り値。
    limits : dict
        資源の上限。
    years : int
        計画年数。

    Returns
    -------
    plotly.graph_objects.Figure
        案を左右に並べた図。
    """
    titles = []
    for name, chosen in plans.items():
        checked = audit(bridges, chosen, limits, years)
        titles.append(
            f"{name}　{checked['cost_myen']:,}百万円、"
            f"通行止め{len(checked['closed'])}橋"
        )
    fig = make_subplots(
        rows=2,
        cols=len(plans),
        row_heights=[0.72, 0.28],
        vertical_spacing=0.1,
        horizontal_spacing=0.08,
        subplot_titles=titles,
    )
    calendar = list(range(1, years + 1))
    for col, chosen in enumerate(plans.values(), 1):
        marks = {(b, y): MARKS.get(w.method, w.method) for b, y, w in chosen}
        fig.add_heatmap(
            x=calendar,
            y=[f"{b.id}{'★' if b.important else ''}" for b in bridges],
            z=history(bridges, chosen, years),
            text=[[marks.get((b.id, y), "") for y in calendar] for b in bridges],
            texttemplate="%{text}",
            textfont={"color": INK, "size": 11},
            colorscale=SCALE,
            zmin=0,
            zmax=20,
            xgap=2,
            ygap=2,
            showscale=False,
            hovertemplate="%{y} %{x}年度<br>残り%{z}年 %{text}<extra></extra>",
            row=1,
            col=col,
        )
        spent = audit(bridges, chosen, limits, years)["use"]
        fig.add_bar(
            x=calendar,
            y=[spent.get(("予算", y), 0) for y in calendar],
            marker={"color": BLUE, "cornerradius": 3},
            width=0.7,
            showlegend=False,
            hovertemplate="%{x}年度<br>%{y}百万円<extra></extra>",
            row=2,
            col=col,
        )
        fig.add_scatter(
            x=calendar,
            y=[limits.get(("予算", y)) for y in calendar],
            mode="lines",
            line={"color": ORANGE, "width": 2, "shape": "hvh"},
            name="予算の上限",
            showlegend=col == 1,
            hovertemplate="上限 %{y}百万円<extra></extra>",
            row=2,
            col=col,
        )
    fig.update_layout(
        title={
            "text": "年度初めの残り年数と補修の年度"
            "<br><sup>橙は5年以下、青は6〜15年、灰は通行止め。★は重要な橋。"
            "予＝予防補修、本＝本格補修、夜＝夜間、新＝新工法</sup>",
            "font": {"size": 18, "color": INK},
        },
        height=860,
        margin={"t": 120},
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        font={"family": "system-ui, Meiryo, sans-serif", "color": MUTED},
        legend={"orientation": "h", "y": -0.08},
    )
    fig.update_xaxes(dtick=1, showgrid=False)
    fig.update_xaxes(title="年度", row=2)
    fig.update_yaxes(autorange="reversed", dtick=1, row=1)
    fig.update_yaxes(title="費用（百万円）", gridcolor=GRID, row=2, col=1)
    fig.update_yaxes(gridcolor=GRID, row=2)
    return fig


def main():
    """基本条件の比較を output/ に保存する。"""
    bridges, works, limits = read_data()
    plans = compare(bridges, works, limits)
    table = rows(plans)
    path = ROOT / "output/plans.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, table[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    plot(bridges, plans, limits).write_html(
        ROOT / "output/optimal_plan.html",
        div_id="optimal-plan",
        config={"displaylogo": False},
    )


if __name__ == "__main__":
    main()
