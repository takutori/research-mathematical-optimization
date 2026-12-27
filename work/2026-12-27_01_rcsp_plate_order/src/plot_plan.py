"""最適手配の輸送・作業・便待ちを同じ時間軸で表示する。"""

import plotly.graph_objects as go

from .report import clock
from .solver import ROOT, read_quotes, schedule


def plot_plan(ids, deadline_h=64, qa_limit=240):
    """原票から工程ごとの時刻を復元して最適案を図示する。

    Parameters
    ----------
    ids : sequence of str
        最適な手配の見積ID列。
    deadline_h : int
        引渡し期限（経過時間）。
    qa_limit : int
        品質担当の利用上限（分）。

    Returns
    -------
    plotly.graph_objects.Figure
        各工程の待ち、輸送、作業を示す工程表。
    """
    quotes = read_quotes()
    by_id = {quote.id: quote for quote in quotes}
    rows = schedule(quotes, ids)
    colors = {
        "定期便": "#3173b5",
        "通常作業": "#087f76",
        "優先・臨時": "#c45418",
        "便待ち": "#bbc9da",
    }
    stages = ["切削", "寸法検査", "洗浄", "めっき", "最終検査", "梱包", "引渡し"]
    labels = [
        f"{by_id[r['id']].to_state}   {stage}"
        for r, stage in zip(rows[1::2], stages, strict=False)
    ]
    labels.append("T   引渡し")
    fig = go.Figure()
    shown = set()
    for index, row in enumerate(rows):
        quote = by_id[row["id"]]
        lane = labels[index // 2]
        start = row["start_h"]
        wait = row["wait_h"]
        if wait:
            fig.add_bar(
                y=[lane],
                x=[wait],
                base=[start - wait],
                name="便待ち",
                marker_color=colors["便待ち"],
                showlegend="便待ち" not in shown,
                hovertemplate=f"{clock(start - wait)} → {clock(start)}<br>定期便を{wait}時間待つ<extra></extra>",
            )
            shown.add("便待ち")
        if "優先" in quote.operation or "臨時" in quote.operation:
            group = "優先・臨時"
        elif quote.to_state.endswith("_in"):
            group = "定期便"
        else:
            group = "通常作業"
        fig.add_bar(
            y=[lane],
            x=[quote.elapsed_h],
            base=[start],
            name=group,
            marker_color=colors[group],
            showlegend=group not in shown,
            text=[quote.id if quote.elapsed_h >= 4 else ""],
            textposition="inside",
            insidetextanchor="middle",
            textfont_color="white",
            hovertemplate=(
                f"<b>{quote.id}　{quote.operation}</b><br>{quote.from_state} → {quote.to_state}"
                f"<br>{clock(start)} → {clock(row['end_h'])}（{quote.elapsed_h}時間）"
                f"<br>{quote.cost_yen:,}円 ／ 品質担当 {quote.qa_min}分"
                f"<br>累積 {row['cumulative_qa_min']}分<extra></extra>"
            ),
        )
        shown.add(group)
        if index % 2 or index == len(rows) - 1:
            fig.add_annotation(
                x=row["end_h"],
                y=lane,
                text=clock(row["end_h"]),
                showarrow=False,
                xanchor="left",
                xshift=5,
                font_color="#20364d",
            )
    cost = sum(row["cost_yen"] for row in rows)
    end = rows[-1]["end_h"]
    qa = rows[-1]["cumulative_qa_min"]
    ticks = list(range(0, deadline_h + 1, 8))
    fig.update_traces(orientation="h", width=0.58)
    fig.add_vline(x=deadline_h, line_dash="dot", line_color="#9d3434", layer="below")
    fig.update_layout(
        title={
            "text": f"<b>最適手配　{cost:,}円</b>　｜　{end}時間で引渡し　｜　品質担当 {qa}分"
            f"<br><sup>納期まで {deadline_h - end}時間　・　品質枠の残り {qa_limit - qa}分　・　便待ち計 {sum(r['wait_h'] for r in rows)}時間</sup>"
        },
        template="plotly_white",
        height=570,
        barmode="overlay",
        font={"family": "Meiryo, sans-serif", "color": "#16344c"},
        margin={"l": 125, "r": 15, "t": 100, "b": 90},
        legend={"orientation": "h", "y": -0.15, "itemclick": False, "itemdoubleclick": False},
        yaxis={"categoryorder": "array", "categoryarray": labels, "autorange": "reversed"},
        xaxis={
            "range": [0, deadline_h + 11],
            "tickvals": ticks,
            "ticktext": [clock(t).replace("曜", "<br>") for t in ticks],
            "gridcolor": "#e3ebf3",
        },
    )
    return fig


def export_plan(fig):
    """単独で開けるHTMLに手配図を保存する。

    Parameters
    ----------
    fig : plotly.graph_objects.Figure
        保存対象の工程表。
    """
    fig.write_html(
        ROOT / "output/optimal_plan.html",
        div_id="optimal-plan",
        config={"displaylogo": False},
    )
