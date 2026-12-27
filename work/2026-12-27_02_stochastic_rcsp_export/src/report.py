"""現行ルールと提案の手配を比べる表と図を作る。"""

import csv

from plotly.subplots import make_subplots

from .evaluate import average_plan
from .plot_evaluation import BLUE, GRID, INK, MUTED, ORANGE
from .solver import ROOT, evaluate, read_services, solve


def percentile(arrivals, level):
    """到着日の分布から、確率が level 以上になる最初の日を求める。

    Parameters
    ----------
    arrivals : dict of int to float
        日ごとの確率。
    level : float
        累積確率。

    Returns
    -------
    int
        到着日。
    """
    total = 0
    for day in sorted(arrivals):
        total += arrivals[day]
        if total >= level - 1e-9:
            return day
    return max(arrivals)


def compare(services, start_day=0, due_day=35, co2_limit=8000, target=0.95):
    """現行ルールと提案の手配を、同じ分布で評価する。

    Parameters
    ----------
    services : list of Service
        所要日数の分布が付いたサービス。
    start_day : int
        出荷できる日。
    due_day : int
        納期の日。
    co2_limit : float
        排出量の上限（kg）。
    target : float
        提案に求める納期遵守確率。

    Returns
    -------
    dict of str to tuple
        案の名前ごとの、集計結果と手配ごとの到着日の分布。
        手配がない案は含めない。
    """
    plans = {
        "現行ルール": average_plan(services, start_day, due_day, co2_limit),
        "提案": solve(services, start_day, due_day, co2_limit, target),
    }
    return {
        name: evaluate(services, plan.ids, start_day, due_day)
        for name, plan in plans.items()
        if plan
    }


def rows(services, plans):
    """手配の明細を、1手配1行の表にする。

    Parameters
    ----------
    services : list of Service
        元のサービス。
    plans : dict of str to tuple
        compare の戻り値。

    Returns
    -------
    list of dict
        案、順番、内容、費用、完了日の中央値と5%点・95%点。
    """
    by_id = {s.id: s for s in services}
    result = []
    for name, (_, steps) in plans.items():
        for number, step in enumerate(steps, 1):
            service = by_id[step["id"]]
            result.append(
                {
                    "plan": name,
                    "number": number,
                    "service_id": service.id,
                    "from_state": service.from_state,
                    "to_state": service.to_state,
                    "operation": service.operation,
                    "cost_yen": service.cost_yen,
                    "co2_kg": service.co2_kg,
                    "end_day_p5": percentile(step["arrivals"], 0.05),
                    "end_day_p50": percentile(step["arrivals"], 0.5),
                    "end_day_p95": percentile(step["arrivals"], 0.95),
                }
            )
    return result


def plot(plans, due_day=35):
    """工場への到着日の分布を、案ごとに並べて描く。

    Parameters
    ----------
    plans : dict of str to tuple
        compare の戻り値。
    due_day : int
        納期の日。

    Returns
    -------
    plotly.graph_objects.Figure
        納期内を青、納期後を橙にした棒グラフ。
    """
    titles = [
        f"{name}　{plan.cost_yen / 1e4:.0f}万円、納期を守れる確率{plan.on_time:.1%}"
        for name, (plan, _) in plans.items()
    ]
    fig = make_subplots(
        rows=len(plans), cols=1, shared_xaxes=True, subplot_titles=titles
    )
    for row, (_, steps) in enumerate(plans.values(), 1):
        arrivals = steps[-1]["arrivals"]
        for color, name, late in [(BLUE, "納期内", False), (ORANGE, "納期後", True)]:
            days = [d for d in arrivals if (d > due_day) == late]
            fig.add_bar(
                x=days,
                y=[arrivals[d] * 100 for d in days],
                name=name,
                width=0.85,
                marker={"color": color, "cornerradius": 3},
                legendgroup=name,
                showlegend=row == 1,
                hovertemplate="%{x}日目<br>%{y:.1f}%<extra></extra>",
                row=row,
                col=1,
            )
        fig.add_vline(x=due_day + 0.5, line_color=INK, line_width=1, row=row, col=1)
    fig.update_layout(
        title={"text": "工場に着く日の分布", "font": {"size": 18, "color": INK}},
        height=270 * len(plans) + 120,
        barmode="overlay",
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        font={"family": "system-ui, Meiryo, sans-serif", "color": MUTED},
        legend={"orientation": "h", "y": -0.12},
    )
    fig.update_xaxes(showgrid=False, linecolor="#c2c2c2")
    fig.update_xaxes(title="出荷できる日からの日数", row=len(plans), col=1)
    fig.update_yaxes(title="確率（%）", gridcolor=GRID)
    return fig


def main():
    """基本条件の比較を output/ に保存する。"""
    services = read_services()
    plans = compare(services)
    table = rows(services, plans)
    path = ROOT / "output/plans.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, table[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    plot(plans).write_html(
        ROOT / "output/optimal_plan.html",
        div_id="optimal-plan",
        config={"displaylogo": False},
    )


if __name__ == "__main__":
    main()
