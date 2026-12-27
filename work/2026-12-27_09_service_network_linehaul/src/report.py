"""計画の明細と図を output/ に保存する。"""

import pandas as pd

from . import charts
from .rule import current_rule
from .solver import ROOT, audit, read_data, solve


def rows(data, plans):
    """計画を、荷物ごとの経路の明細にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (table, trucks) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの荷物。
    """
    return pd.DataFrame(
        [
            {
                "plan": plan,
                "origin": path[0],
                "destination": path[-1],
                "boxes": data.demand[path[0], path[-1]],
                "transfers": len(path) - 2,
                "path": "→".join(path),
            }
            for plan, chosen in plans.items()
            for path in audit(data, *chosen)["paths"].values()
        ]
    )


def truck_rows(data, plans):
    """計画を、区間ごとの台数の明細にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (table, trucks) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が、台数のある一つの区間。
    """
    return pd.DataFrame(
        [
            {
                "plan": plan,
                "origin": i,
                "destination": j,
                "trucks": trucks[i, j],
                "boxes": load,
                "load_percent": round(100 * load / (data.size * trucks[i, j]), 1),
            }
            for plan, (table, trucks) in plans.items()
            for (i, j), load in audit(data, table, trucks)["load"].items()
            if trucks.get((i, j))
        ]
    )


def direction_table(data, table):
    """行き先表を、今いる拠点を行、着地を列とする表にする。

    Parameters
    ----------
    data : Data
        入力。
    table : dict
        (今いる拠点, 着地) から次の拠点への対応。

    Returns
    -------
    pandas.DataFrame
        中身が次の拠点の表。
    """
    return pd.DataFrame(
        [[table.get((i, d), "—") for d in data.nodes] for i in data.nodes],
        index=pd.Index(data.nodes, name="今いる拠点"),
        columns=data.nodes,
    )


def summary(data, plans):
    """計画ごとの費用、台数、積載率、守れない上限をまとめる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (table, trucks) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの計画。
    """
    result = []
    for plan, chosen in plans.items():
        checked, count = audit(data, *chosen), sum(chosen[1].values())
        result.append(
            {
                "計画": plan,
                "費用（千円）": checked["cost_yen"] / 1000,
                "台数": count,
                "平均積載率（%）": round(100 * sum(checked["load"].values()) / (data.size * count), 1),
                "積み替え（台車）": sum(checked["moved"].values()),
                "守れない上限": "、".join(checked["problems"]) or "なし",
            }
        )
    return pd.DataFrame(result)


def plot(data, plans):
    """区間ごとの台数を、計画どうしで比べる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        計画の名前から (table, trucks) への対応。

    Returns
    -------
    plotly.graph_objects.Figure
        棒グラフ。どの計画も使わない区間は省く。
    """
    used = [a for a in data.lanes if any(trucks.get(a) for _, trucks in plans.values())]
    return charts.grouped(
        "区間ごとの台数",
        "一晩の台数",
        [f"{i}→{j}" for i, j in used],
        {name: [trucks.get(a, 0) for a in used] for name, (_, trucks) in plans.items()},
        "台",
    )


def main():
    """現行ルールと提案を求め、明細と図を保存する。"""
    data = read_data()
    found = solve(data)
    plans = {"現行ルール": current_rule(data), "提案": (found.table, found.trucks)}
    table = summary(data, plans)
    print(table.to_string(index=False))
    (ROOT / "output").mkdir(exist_ok=True)
    for name, content in (("plans", rows(data, plans)), ("trucks", truck_rows(data, plans))):
        path = ROOT / f"output/{name}.csv"
        content.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\n")
    direction = direction_table(data, found.table).reset_index()
    direction.to_csv(
        ROOT / "output/direction_table.csv", index=False, encoding="utf-8-sig", lineterminator="\n"
    )
    moved = charts.grouped(
        "拠点ごとの積み替えと上限",
        "一晩の積み替え（台車）",
        data.nodes,
        {name: audit(data, *plan)["moved"].values() for name, plan in plans.items()}
        | {"上限": data.capacity.values()},
        "台車",
    )
    tiles = [
        (f"{r['計画']}（{r['台数']}台、積載率{r['平均積載率（%）']}%）", f"{r['費用（千円）']:,.0f}千円/晩")
        for _, r in table.iterrows()
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "行き先表とトラックの台数",
        tiles,
        {"計画の比較": [plot(data, plans), moved]},
        {"提案の行き先表（行は今いる拠点、列は着地、中身は次の拠点）": direction},
    )


if __name__ == "__main__":
    main()
