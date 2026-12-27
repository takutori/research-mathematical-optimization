"""計画の明細と図を output/ に保存する。"""

import pandas as pd

from . import charts
from .rule import current_rule
from .solver import KINDS, ROOT, audit, read_data, slot_name, solve

PAINT = dict(zip(KINDS, ("#f6c6b0", "#bcd7f7", "#e3e3e3"), strict=True))


def rows(data, plans):
    """計画を、注文ごとの明細にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        計画の名前から、注文から枠の番号への対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの注文。line は枠の中での並び順で、機械の番号の代わりに使う。
    """
    table = []
    for plan, chosen in plans.items():
        lines = {}
        for i, t in sorted(chosen.items(), key=lambda item: (item[1], item[0])):
            lines[t] = lines.get(t, 0) + 1
            jigs, due, kind = data.orders[i]
            table.append(
                {
                    "plan": plan,
                    "slot": t,
                    "slot_name": slot_name(data, t),
                    "line": lines[t],
                    "order": i,
                    "jigs": ";".join(jigs),
                    "kind": kind,
                    "due_slot": due,
                }
            )
    return pd.DataFrame(table).astype({"due_slot": "Int64"})


def summary(data, plans):
    """計画ごとの枠の数と、守れない要望をまとめる。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        計画の名前から、注文から枠の番号への対応。

    Returns
    -------
    pandas.DataFrame
        1行が一つの計画。
    """
    result = []
    for plan, chosen in plans.items():
        checked = audit(data, chosen)
        rate = 100 * len(chosen) / (data.machines * checked["used"])
        result.append(
            {
                "計画": plan,
                "動かす枠": checked["used"],
                "機械の稼働率（%）": round(rate, 1),
                "最後の枠": slot_name(data, max(chosen.values())),
                "守れない要望": "、".join(checked["problems"]) or "なし",
            }
        )
    return pd.DataFrame(result)


def board(data, table, title):
    """1つの計画を、横が枠、縦が機械の予定表に描く。

    Parameters
    ----------
    data : Data
        入力。
    table : pandas.DataFrame
        rows の戻り値のうち、1つの計画の行。
    title : str
        見出し。

    Returns
    -------
    plotly.graph_objects.Figure
        色が加工の種類、中の文字が注文と治具の予定表。
    """
    fig = charts.base(title, "半日の枠", "", 130 + 62 * data.machines)
    slots = range(1, max(data.slots, table["slot"].max()) + 1)
    for kind, group in table.groupby("kind"):
        fig.add_bar(
            x=[slot_name(data, t) for t in group["slot"]],
            y=[0.9] * len(group),
            base=group["line"] - 0.45,
            width=0.94,
            name=kind,
            marker={"color": PAINT[kind]},
            text=[
                f"<b>{i}</b><br>{j.replace(';', ' ')}"
                for i, j in zip(group["order"], group["jigs"], strict=True)
            ],
            textposition="inside",
            insidetextanchor="middle",
            textangle=0,
            textfont={"color": charts.INK, "size": 12},
            hovertemplate="%{x}<br>%{text}<extra>" + kind + "</extra>",
        )
    fig.update_layout(barmode="overlay", bargap=0)
    fig.update_xaxes(
        type="category",
        categoryorder="array",
        categoryarray=[slot_name(data, t) for t in slots],
        range=[-0.5, len(slots) - 0.5],
        showgrid=False,
    )
    lines = list(range(1, data.machines + 1))
    fig.update_yaxes(
        tickvals=lines,
        ticktext=[f"機械{n}" for n in lines],
        range=[data.machines + 0.5, 0.5],
        showgrid=False,
    )
    return fig


def jig_board(data, plan):
    """治具ごとに、どの枠でどの注文が使うかを描く。

    Parameters
    ----------
    data : Data
        入力。
    plan : dict
        注文から枠の番号への対応。

    Returns
    -------
    plotly.graph_objects.Figure
        色の濃さが使う個数、中の文字が注文の表。
    """
    slots = range(1, data.slots + 1)
    text = [
        [" ".join(i for i in data.users(j) if plan.get(i) == t) for t in slots] for j in data.jigs
    ]
    fig = charts.base("どの枠でも、治具を使う注文は個数以内", "半日の枠", "", 90 + 38 * len(data.jigs))
    fig.add_heatmap(
        x=[slot_name(data, t) for t in slots],
        y=[f"{j}（{c}個）" for j, c in data.jigs.items()],
        z=[[len(v.split()) for v in line] for line in text],
        text=text,
        texttemplate="%{text}",
        colorscale=[[0, "#f4f4f4"], [0.5, "#cce3fd"], [1, "#84b9f3"]],
        zmin=0,
        zmax=2,
        showscale=False,
        xgap=2,
        ygap=2,
        hovertemplate="%{y}<br>%{x}<br>%{text}<extra></extra>",
    )
    fig.update_xaxes(type="category", showgrid=False)
    fig.update_yaxes(type="category", autorange="reversed", showgrid=False)
    return fig


def main():
    """現行ルールと提案を求め、明細と図を保存する。"""
    data = read_data()
    found = solve(data)
    plans = {"現行ルール": current_rule(data), "提案": found.plan}
    table, totals = rows(data, plans), summary(data, plans)
    print(totals.to_string(index=False))
    (ROOT / "output").mkdir(exist_ok=True)
    table.to_csv(ROOT / "output/plans.csv", index=False, encoding="utf-8-sig", lineterminator="\n")
    tiles = [
        (f"{r['計画']}（稼働率{r['機械の稼働率（%）']}%）", f"{r['動かす枠']}枠")
        for _, r in totals.iterrows()
    ]
    boards = [
        board(data, table[table["plan"] == plan], f"{plan}：{totals['動かす枠'][n]}枠で終わる")
        for n, plan in reversed(list(enumerate(plans)))
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "注文を入れる半日枠",
        tiles,
        {"最適解の1例": [boards[0], jig_board(data, found.plan)], "現行ルール": [boards[1]]},
        {"注文ごとの明細": table},
    )


if __name__ == "__main__":
    main()
