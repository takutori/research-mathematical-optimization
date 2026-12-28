"""配置の明細と、画面で動かせるレイアウト図を作る。"""

import pandas as pd

from . import charts
from .rule import current_rule
from .solver import ROOT, audit, propose, read_data
from .tabu import search

STILL, MOVED, FIXED, EMPTY = "#dfe6ee", "#f7c59b", "#b9c2cc", "#ffffff"
SHORT, LONG = "#7fb2e8", "#d9480f"
# これ以上離れた運搬を「遠い」として色を変える（m）。
FAR = 30


def layout_rows(data, plans):
    """案ごとの、設備の置き場所を表にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        案の名前から、設備から区画への対応。

    Returns
    -------
    pandas.DataFrame
        1行が、一つの案の一つの設備。
    """
    return pd.DataFrame(
        {
            "plan": name,
            "machine": i,
            "current_zone": it.zone,
            "zone": plan[i],
            "moved": int(plan[i] != it.zone),
        }
        for name, plan in plans.items()
        for i, it in data.machines.items()
    )


def flow_rows(data, plans):
    """案ごとの、設備の間の運搬を表にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        案の名前から、設備から区画への対応。

    Returns
    -------
    pandas.DataFrame
        1行が、一つの案の一つの設備の組。work は1日の運搬量（パレット・m）。
    """
    rows = []
    for name, plan in plans.items():
        for (a, b), pallets in data.flows().items():
            gap = data.distance(plan[a], plan[b])
            rows.append(
                {
                    "plan": name,
                    "machine_a": a,
                    "machine_b": b,
                    "pallets": pallets,
                    "distance_m": gap,
                    "work": pallets * gap,
                }
            )
    return pd.DataFrame(rows)


def draw_layout(fig, data, plan, visible=True):
    """区画、設備、運搬の線を、一つの案として図に加える。

    Parameters
    ----------
    fig : plotly.graph_objects.Figure
        加える先。
    data : Data
        入力。
    plan : dict
        設備から区画への対応。
    visible : bool
        最初から見せるか。

    Returns
    -------
    int
        加えた系列の数。
    """
    before = len(fig.data)
    for (a, b), pallets in sorted(data.flows().items(), key=lambda item: item[1]):
        p, q = data.zones[plan[a]], data.zones[plan[b]]
        gap = data.distance(plan[a], plan[b])
        fig.add_scatter(
            x=[p.x, (p.x + q.x) / 2, q.x],
            y=[p.y, (p.y + q.y) / 2, q.y],
            mode="lines",
            line={"color": LONG if gap >= FAR else SHORT, "width": 1 + pallets / 6},
            opacity=0.75,
            hovertemplate=f"{a}と{b}<br>1日{pallets:g}パレット × {gap:g}m<extra></extra>",
            showlegend=False,
            visible=visible,
        )
    colors, texts, tips = [], [], []
    inside = {k: i for i, k in plan.items()}
    for k, z in data.zones.items():
        i = inside.get(k)
        moved = i is not None and data.machines[i].zone != k
        if i is None:
            colors.append(EMPTY)
        elif data.machines[i].fixed:
            colors.append(FIXED)
        else:
            colors.append(MOVED if moved else STILL)
        texts.append(f"<b>{i or '空き'}</b><br>{k}{'・強い床' if z.strong else ''}")
        came = f"<br>{data.machines[i].zone}から移動" if moved else ""
        tips.append(f"{k}　{i or '空き'}{came}")
    fig.add_scatter(
        x=[z.x for z in data.zones.values()],
        y=[z.y for z in data.zones.values()],
        mode="markers+text",
        marker={
            "symbol": "square",
            "size": 66,
            "opacity": 1,
            "color": colors,
            "line": {"color": "#8b97a3", "width": 1},
        },
        text=texts,
        textfont={"size": 11, "color": charts.INK},
        customdata=tips,
        hovertemplate="%{customdata}<extra></extra>",
        showlegend=False,
        visible=visible,
    )
    return len(fig.data) - before


def frame(title):
    """工場の床を描く、軸のない図を作る。"""
    fig = charts.base(title, "", "", 540)
    fig.update_layout(margin={"l": 10, "r": 10, "t": 110, "b": 20}, hovermode="closest")
    fig.update_xaxes(range=[-1, 73], visible=False)
    fig.update_yaxes(range=[-1, 31], visible=False)
    return fig


def compare(data, plans):
    """案をボタンで切り替えるレイアウト図を作る。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to dict
        案の名前から、設備から区画への対応。最後の案を最初に見せる。

    Returns
    -------
    plotly.graph_objects.Figure
        切り替えのできる図。
    """
    names = list(plans)

    def heading(name):
        found = audit(data, plans[name])
        return f"{name}：1日 {found['value']:,.0f} パレット・m、動かす設備 {len(found['moved'])}台"

    fig = frame(heading(names[-1]))
    owners = []
    for name in names:
        owners += [name] * draw_layout(fig, data, plans[name], name == names[-1])
    buttons = [
        {
            "label": name,
            "method": "update",
            "args": [{"visible": [o == name for o in owners]}, {"title.text": heading(name)}],
        }
        for name in names
    ]
    menu = {
        "type": "buttons",
        "direction": "right",
        "x": 0,
        "y": 1.02,
        "xanchor": "left",
        "yanchor": "bottom",
        "active": len(names) - 1,
        "buttons": buttons,
    }
    fig.update_layout(updatemenus=[menu])
    return fig


def steps_of(data, steps):
    """タブーサーチの最初の数手を、配置と説明の並びにする。

    Parameters
    ----------
    data : Data
        入力。
    steps : int
        手数。

    Yields
    ------
    tuple
        配置と、その手の説明。
    """
    found, zones, previous = search(data, steps), list(data.zones), None
    for t in range(steps + 1):
        plan = {i: zones[found.places[t][n]] for n, i in enumerate(data.machines)}
        note = "今の配置"
        if previous is not None:
            change = [i for i in plan if plan[i] != previous[i]]
            note = "と".join(change) + ("を入れ替え" if len(change) == 2 else "を空きへ移動")
            gap = found.trail[t] - found.trail[t - 1]
            note += f"（{gap:+,.0f}）" if gap else "（変わらない）"
        if found.broken[t]:
            note += "　要望を守れていない途中の配置"
        yield plan, f"{t}手目　{found.trail[t]:,.0f} パレット・m　{note}"
        previous = plan


def replay(data, steps=12):
    """タブーサーチが配置を変えていく様子を、1手ずつ見る図を作る。

    Parameters
    ----------
    data : Data
        入力。
    steps : int
        見せる手数。

    Returns
    -------
    plotly.graph_objects.Figure
        スライダーで手数を選ぶ図。
    """
    fig, owners, titles = frame(""), [], []
    for t, (plan, title) in enumerate(steps_of(data, steps)):
        titles.append(title)
        owners += [t] * draw_layout(fig, data, plan, t == 0)
    choices = [
        {
            "label": str(t),
            "method": "update",
            "args": [{"visible": [o == t for o in owners]}, {"title.text": title}],
        }
        for t, title in enumerate(titles)
    ]
    slider = {"currentvalue": {"prefix": "手数 "}, "steps": choices}
    fig.update_layout(title_text=titles[0], height=600, margin_b=90, sliders=[slider])
    return fig


def trail_chart(data, steps=40):
    """タブーサーチと現行ルールの、手数ごとの運搬量を比べる。

    Parameters
    ----------
    data : Data
        入力。
    steps : int
        描く手数。

    Returns
    -------
    plotly.graph_objects.Figure
        折れ線グラフ。白抜きの点は、要望を守れていない途中の配置。
    """
    found = search(data, steps)
    stop = audit(data, current_rule(data))["value"]
    fig = charts.base(
        "一度悪くなる手を受け入れたから、もっと良い配置に届いた",
        "手数",
        "1日の運搬量（パレット・m）",
    )
    fig.add_scatter(
        x=list(range(steps + 1)),
        y=found.trail,
        mode="lines+markers",
        line={"color": charts.BLUE, "width": 2},
        marker={
            "size": 8,
            "color": ["#ffffff" if bad else charts.BLUE for bad in found.broken],
            "line": {"color": charts.BLUE, "width": 1.5},
        },
        name="タブーサーチ（白抜きは、要望を守れていない途中の配置）",
        hovertemplate="%{x}手目　%{y:,.0f}<extra></extra>",
    )
    fig.add_scatter(
        x=[0, steps],
        y=[stop, stop],
        mode="lines",
        line={"color": charts.ORANGE, "dash": "dash", "width": 2},
        name="良くなる手だけを選ぶと、ここで止まる",
        hovertemplate="%{y:,.0f}<extra></extra>",
    )
    return fig


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found = propose(data)
    plans = {"今の配置": data.current(), "現行ルール": current_rule(data), "提案": found.plan}
    layout, flows = layout_rows(data, plans), flow_rows(data, plans)
    layout.to_csv(ROOT / "output/plans.csv", index=False, encoding="utf-8-sig")
    flows.to_csv(ROOT / "output/flows.csv", index=False, encoding="utf-8-sig")
    now = audit(data, plans["今の配置"])["value"]
    top = flows.pivot(index=["machine_a", "machine_b"], columns="plan", values="work")
    top = top.assign(cut=top["今の配置"] - top["提案"]).sort_values("cut", ascending=False)
    names = [f"{a}と{b}" for a, b in top.index]
    pick = [*range(6), *range(len(top) - 3, len(top))]
    tiles = [
        ("1日の運搬量", f"{found.value:,.0f} パレット・m"),
        ("今の配置より", f"{1 - found.value / now:.0%} 減"),
        ("動かす設備", f"{len(audit(data, found.plan)['moved'])} 台"),
        ("最適の保証", "あり" if found.status == "最適" else "なし"),
    ]
    change = charts.grouped(
        "減った量が大きい6組と、増えた量が大きい3組",
        "1日の運搬量（パレット・m）",
        [names[n] for n in pick],
        {c: top[c].iloc[pick] for c in ("今の配置", "提案")},
        "パレット・m",
    )
    parts = {
        "工場のレイアウト": [compare(data, plans)],
        "どの運搬が変わったか": [change],
        "タブーサーチの動き": [trail_chart(data), replay(data)],
    }
    tables = {"設備の置き場所": layout, "設備の間の運搬": flows}
    path = ROOT / "output/optimal_plan.html"
    charts.export(path, "工場レイアウトの最適案", tiles, parts, tables)


if __name__ == "__main__":
    main()
