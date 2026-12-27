"""計画の明細と図を output/ に保存する。"""

import pandas as pd

from . import charts
from .rule import current_rule
from .solver import ROOT, audit, read_data, solve


def rows(data, plans):
    """計画を、工場・製品・地域ごとの明細にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        計画の名前から割り当てへの対応。

    Returns
    -------
    pandas.DataFrame
        1行が、工場から地域へ送る一つの製品。
    """
    return pd.DataFrame(
        [
            {
                "plan": plan,
                "plant": j,
                "product": k,
                "region": i,
                "pallets": v,
                "minutes": data.lines[j, k][0] * v,
                "freight_yen": data.freight[j, i] * v,
            }
            for plan, ship in plans.items()
            for (i, j, k), v in sorted(ship.items(), key=lambda item: (item[0][1], item[0][2]))
        ]
    )


def summary(data, plans):
    """計画ごとの費用、作る組の数、届かない量をまとめる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        計画の名前から割り当てへの対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの計画。
    """
    table = []
    for plan, ship in plans.items():
        checked = audit(data, ship)
        setup = sum(data.lines[key][2] for key in checked["made"])
        table.append(
            {
                "計画": plan,
                "費用（千円）": checked["cost_yen"] / 1000,
                "運賃（千円）": (checked["cost_yen"] - setup) / 1000,
                "切替（千円）": setup / 1000,
                "切替の回数": len(checked["made"]),
                "届かない枚数": sum(checked["missing"].values()),
            }
        )
    return pd.DataFrame(table)


def plot(data, plans):
    """製品ごと・工場ごとの生産量を、計画ごとの表の形で示す。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        計画の名前から割り当てへの対応。

    Returns
    -------
    list of plotly.graph_objects.Figure
        計画ごとの図。色の濃さが量を表す。
    """
    figs = []
    for plan, ship in plans.items():
        made = audit(data, ship)["made"]
        table = pd.DataFrame(
            [[made.get((j, k)) for k in data.products] for j in data.capacity],
            index=list(data.capacity),
            columns=data.products,
        ).astype(float)
        fig = charts.heatmap(f"{plan}: 工場ごとの生産量", "製品", "工場", table, "枚", ".0f")
        for note in fig.layout.annotations:
            if note.text == "不可":
                note.text = "" if (note.y, note.x) in data.lines else "作れない"
        figs.append(fig)
    return figs


def main():
    """現行ルールと提案を求め、明細と図を保存する。"""
    data = read_data()
    plans = {"現行ルール": current_rule(data)[0], "提案": solve(data).ship}
    table = summary(data, plans)
    print(table.to_string(index=False))
    (ROOT / "output").mkdir(exist_ok=True)
    rows(data, plans).to_csv(
        ROOT / "output/plans.csv", index=False, encoding="utf-8-sig", lineterminator="\n"
    )
    hours = charts.grouped(
        "工場の時間の使い方",
        "使用率（%）",
        data.capacity,
        {
            name: [100 * v / data.capacity[j] for j, v in audit(data, ship)["minutes"].items()]
            for name, ship in plans.items()
        },
        "%",
    )
    tiles = [
        (f"{r['計画']}の費用（届かない{r['届かない枚数']}枚）", f"{r['費用（千円）']:,.0f}千円")
        for _, r in table.iterrows()
    ]
    path = ROOT / "output/optimal_plan.html"
    charts.export(path, "飲料の生産と配送の分担", tiles, {"計画の比較": [*plot(data, plans), hours]})


if __name__ == "__main__":
    main()
