"""計画の明細と図を output/ に保存する。"""

import pandas as pd

from . import charts
from .rule import current_rule
from .solver import ROOT, audit, read_data, solve


def rows(data, plans):
    """計画を、便に載せる荷物ごとの明細にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (trips, flow) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が、一つの区間に載せる一つの荷物。
    """
    return pd.DataFrame(
        [
            {
                "plan": plan,
                "origin": i,
                "destination": j,
                "trips": trips[i, j],
                "shipment": f"{k[0]}→{k[1]}",
                "pallets": v,
            }
            for plan, (trips, flow) in plans.items()
            for (k, (i, j)), v in sorted(
                flow.items(), key=lambda item: (list(data.lanes).index(item[0][1]), item[0][0])
            )
            if v
        ]
    )


def summary(data, plans):
    """計画ごとの費用、便数、積載率、守れない上限をまとめる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (trips, flow) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの計画。
    """
    table = []
    for plan, (trips, flow) in plans.items():
        checked, count = audit(data, trips, flow), sum(trips.values())
        table.append(
            {
                "計画": plan,
                "費用（千円）": checked["cost_yen"] / 1000,
                "便数": count,
                "平均積載率（%）": round(100 * sum(checked["load"].values()) / (data.size * count), 1),
                "積み替え（枚）": checked["moved"],
                "守れない上限": "、".join(checked["problems"]) or "なし",
            }
        )
    return pd.DataFrame(table)


def plot(data, plans):
    """区間ごとの便数を、計画どうしで比べる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (trips, flow) への対応。

    Returns
    -------
    plotly.graph_objects.Figure
        棒グラフ。どの計画も使わない区間は省く。
    """
    used = [a for a in data.lanes if any(trips.get(a) for trips, _ in plans.values())]
    return charts.grouped(
        "区間ごとの便数",
        "1週間の便数",
        [f"{i.removesuffix('工場')}→{j}" for i, j in used],
        {name: [trips.get(a, 0) for a in used] for name, (trips, _) in plans.items()},
        "便",
    )


def main():
    """現行ルールと提案を求め、明細と図を保存する。"""
    data = read_data()
    found = solve(data)
    plans = {"現行ルール": current_rule(data), "提案": (found.trips, found.flow)}
    table = summary(data, plans)
    print(table.to_string(index=False))
    (ROOT / "output").mkdir(exist_ok=True)
    rows(data, plans).to_csv(
        ROOT / "output/plans.csv", index=False, encoding="utf-8-sig", lineterminator="\n"
    )
    arrivals = charts.grouped(
        "倉庫ごとの着車と上限",
        "1週間の着車（便）",
        data.arrivals,
        {name: audit(data, *plan)["arrivals"].values() for name, plan in plans.items()}
        | {"上限": data.arrivals.values()},
        "便",
    )
    tiles = [
        (f"{r['計画']}（{r['便数']}便、積載率{r['平均積載率（%）']}%）", f"{r['費用（千円）']:,.0f}千円/週")
        for _, r in table.iterrows()
    ]
    path = ROOT / "output/optimal_plan.html"
    charts.export(path, "定期便の区間と便数", tiles, {"計画の比較": [plot(data, plans), arrivals]})


if __name__ == "__main__":
    main()
