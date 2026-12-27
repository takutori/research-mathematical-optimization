"""現行ルールと提案を比べ、計画の明細と図を保存する。"""

import csv

from plotly.subplots import make_subplots

from .diagnose import diagnose
from .rule import current_rule
from .solver import ROOT, audit, read_data, solve

BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#8a8a8a"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"


def weekly(data, arcs, flow, kind):
    """種類ごとの量を週ごとに合計する。

    Parameters
    ----------
    data : Data
        入力。
    arcs : list of Arc
        枝。
    flow : sequence of int
        枝の流量。
    kind : str
        枝の種類。

    Returns
    -------
    list of int
        第1週からの合計（ロット）。
    """
    total = dict.fromkeys(data.periods, 0)
    for a, x in zip(arcs, flow, strict=True):
        if a.kind == kind:
            total[a.week] += x
    return list(total.values())


def breakdown(arcs, flow):
    """費用を種類ごとに合計する。

    Parameters
    ----------
    arcs : list of Arc
        枝。
    flow : sequence of int
        枝の流量。

    Returns
    -------
    dict of str to int
        種類ごとの費用（千円）。
    """
    total = {}
    for a, x in zip(arcs, flow, strict=True):
        total[a.kind] = total.get(a.kind, 0) + a.cost * x
    total.pop("使わない能力")
    return total


def rows(data, arcs, plans):
    """案ごとの計画を、1区間1週1行の明細にする。

    Parameters
    ----------
    data : Data
        入力。
    arcs : list of Arc
        枝。
    plans : dict of str to sequence of int
        案の名前から流量への対応。

    Returns
    -------
    list of dict
        種類、場所、週、量（ロット）、費用（千円）。0の行は除く。
    """
    return [
        {
            "plan": plan,
            "week": a.week,
            "monday": data.weeks[a.week - 1],
            "kind": a.kind,
            "place": a.place,
            "lots": x,
            "cost_kyen": a.cost * x,
        }
        for plan, flow in plans.items()
        for a, x in zip(arcs, flow, strict=True)
        if x and a.kind != "使わない能力"
    ]


def plot(data, arcs, plans, notes):
    """週ごとの生産・需要と、週末の在庫を、案ごとに並べて描く。

    Parameters
    ----------
    data : Data
        入力。
    arcs : list of Arc
        枝。
    plans : dict of str to sequence of int
        案の名前から流量への対応。
    notes : dict of str to str
        案の見出し。

    Returns
    -------
    plotly.graph_objects.Figure
        上段が生産と需要、下段が在庫の図。
    """
    fig = make_subplots(
        rows=2,
        cols=len(plans),
        subplot_titles=[notes[p] for p in plans] + ["週末の在庫"] * len(plans),
        shared_yaxes=True,
        vertical_spacing=0.14,
        horizontal_spacing=0.05,
    )
    weeks = list(data.periods)
    demand = [sum(data.demand[r, t] for r in data.regions) for t in weeks]
    parts = [
        (1, "通常生産", BLUE),
        (1, "残業生産", ORANGE),
        (2, "自社倉庫", AQUA),
        (2, "外部倉庫", GRAY),
    ]
    for col, flow in enumerate(plans.values(), 1):
        for row, kind, color in parts:
            fig.add_bar(
                x=weeks,
                y=weekly(data, arcs, flow, kind),
                name=kind,
                legendgroup=kind,
                showlegend=col == 1,
                marker={"color": color, "line": {"color": "#ffffff", "width": 1}},
                hovertemplate=f"第%{{x}}週<br>{kind} %{{y}}ロット<extra></extra>",
                row=row,
                col=col,
            )
        fig.add_scatter(
            x=weeks,
            y=demand,
            name="需要",
            legendgroup="需要",
            showlegend=col == 1,
            mode="lines+markers",
            line={"color": INK, "width": 2},
            marker={"size": 6},
            hovertemplate="第%{x}週<br>需要 %{y}ロット<extra></extra>",
            row=1,
            col=col,
        )
    fig.update_layout(
        barmode="stack",
        bargap=0.25,
        height=760,
        font={"family": "system-ui, Meiryo, sans-serif", "color": MUTED, "size": 13},
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        margin={"l": 65, "r": 30, "t": 120, "b": 55},
        legend={"orientation": "h", "y": 1.1, "yanchor": "bottom", "x": 0},
    )
    fig.update_xaxes(title="週", dtick=2, gridcolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, rangemode="tozero")
    fig.update_yaxes(title="ロット", col=1)
    return fig


def main(folder=ROOT):
    """入力を読み、最適な計画か、計画が立たない理由を出力する。

    Parameters
    ----------
    folder : pathlib.Path
        入力のあるフォルダ。output/ に結果を保存する。

    Returns
    -------
    str
        担当者に見せる要約。
    """
    data = read_data(folder)
    target = folder / "output"
    target.mkdir(exist_ok=True)
    saved = [target / "plans.csv", target / "optimal_plan.html"]
    found, arcs = solve(data)
    if found.status != "最適":
        # 前回の案が残ると、今回の結果と取り違える。
        for path in saved:
            path.unlink(missing_ok=True)
        if found.status == "実行不能":
            return diagnose(data).message()
        return "未確定: 制限時間内に答えが得られませんでした"
    flow, missing = current_rule(data)
    plans = {"現行ルール": flow, "提案": found.flow}
    short = sum(missing.values())
    notes = {
        "現行ルール": f"現行ルール　{audit(data, arcs, flow)['cost_kyen']:,}千円、"
        + (f"{short}ロット不足" if short else "不足なし"),
        "提案": f"提案　{found.cost_kyen:,}千円、不足なし",
    }
    table = rows(data, arcs, plans)
    with saved[0].open("w", encoding="utf-8-sig", newline="") as sink:
        writer = csv.DictWriter(sink, table[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    plot(data, arcs, plans, notes).write_html(saved[1])
    return "\n".join(notes.values())


if __name__ == "__main__":
    print(main())
