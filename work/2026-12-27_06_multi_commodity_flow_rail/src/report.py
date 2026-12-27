"""計画の明細と図を output/ に保存する。"""

import pandas as pd

from . import charts
from .rule import current_rule
from .solver import ROOT, audit, read_data, solve


def rows(data, plans):
    """計画を、荷物ごと・手段ごとの明細にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (鉄道, トラック) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が、荷物の1区間またはトラック便。
    """
    table = []
    for plan, (rail, truck) in plans.items():
        for k, (origin, destination, kind, boxes, yen) in data.shipments.items():
            head = {"plan": plan, "shipment": k, "kind": kind, "boxes_total": boxes}
            for (load, a), v in rail.items():
                if load == k:
                    size = data.slots[kind]
                    line = {"mode": "鉄道", "origin": a[0], "destination": a[1], "boxes": v}
                    cost = data.rail[a][0] * size * v
                    table.append(head | line | {"slots": size * v, "trucks": 0, "cost_yen": cost})
            if k in truck:
                v, trucks = truck[k]
                line = {"mode": "トラック", "origin": origin, "destination": destination}
                line |= {"boxes": v, "slots": 0, "trucks": trucks, "cost_yen": yen * trucks}
                table.append(head | line)
    return pd.DataFrame(table)


def summary(data, plans):
    """計画ごとの費用、トラック、届かない個数をまとめる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (鉄道, トラック) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの計画。
    """
    table = []
    for plan, (rail, truck) in plans.items():
        checked = audit(data, rail, truck)
        table.append(
            {
                "計画": plan,
                "費用（千円）": checked["cost_yen"] / 1000,
                "トラック（台）": sum(t for _, t in truck.values()),
                "届かない個数": sum(checked["missing"].values()),
            }
        )
    return pd.DataFrame(table)


def plot(data, plans):
    """区間ごとの枠の使用率を比べる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (鉄道, トラック) への対応。

    Returns
    -------
    plotly.graph_objects.Figure
        棒グラフ。
    """
    used = {name: audit(data, *plan)["used"] for name, plan in plans.items()}
    arcs = [a for a in data.rail if data.rail[a][1] and any(u[a] for u in used.values())]
    fig = charts.grouped(
        "幹線の岡山〜福岡と名古屋→東京は、枠がほとんど残らない",
        "枠の使用率（%）",
        ["→".join(a) for a in arcs],
        {name: [100 * u[a] / data.rail[a][1] for a in arcs] for name, u in used.items()},
        "%",
    )
    fig.update_xaxes(tickangle=-60)
    return fig


def main():
    """現行ルールと提案を求め、明細と図を保存する。"""
    data = read_data()
    found = solve(data)
    plans = {"現行ルール": current_rule(data)[:2], "提案": (found.rail, found.truck)}
    table = summary(data, plans)
    print(table.to_string(index=False))
    (ROOT / "output").mkdir(exist_ok=True)
    rows(data, plans).to_csv(
        ROOT / "output/plans.csv", index=False, encoding="utf-8-sig", lineterminator="\n"
    )
    trucks = [k for k in data.shipments if any(k in p[1] for p in plans.values())]
    split = charts.grouped(
        "どの荷物をトラックに回すか",
        "トラック（台）",
        [f"{k} {data.shipments[k][0]}→{data.shipments[k][1]}" for k in trucks],
        {name: [p[1].get(k, (0, 0))[1] for k in trucks] for name, p in plans.items()},
        "台",
    )
    tiles = [
        (f"{r['計画']}の費用（届かない{r['届かない個数']}個）", f"{r['費用（千円）']:,.0f}千円")
        for _, r in table.iterrows()
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "鉄道コンテナの割り当て",
        tiles,
        {"計画の比較": [plot(data, plans), split]},
    )


if __name__ == "__main__":
    main()
