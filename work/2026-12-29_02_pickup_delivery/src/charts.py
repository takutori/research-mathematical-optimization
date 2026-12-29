"""検証と計画の図に共通する、グラフの部品と HTML への保存。"""

import base64
import math
from html import escape

import pandas as pd
import plotly.graph_objects as go

BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
RAMP = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
STYLES = [
    (BLUE, "solid", "circle"),
    (ORANGE, "dash", "square"),
    (AQUA, "dot", "diamond"),
]
STYLE = """
body{margin:0;background:#f9f9f9;color:#191919;font:15px/1.7 system-ui,Meiryo,sans-serif}
main{max-width:960px;margin:auto;padding:32px 20px}h1{font-size:26px}h2{font-size:20px;margin-top:40px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.tile,.card,details{background:#fff;border:1px solid #e7e7e7;border-radius:8px;padding:14px}
.tile span{display:block;color:#666}.tile strong{font-size:24px;font-weight:600}
.card,details{margin-top:14px}summary{cursor:pointer}.scroll{overflow:auto;max-height:420px}
table{border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:4px 10px;border-bottom:1px solid #e7e7e7;text-align:right;white-space:nowrap}
"""


def base(title, x_title, y_title, height=400):
    """共通の書式を設定した空の図を作る。

    Parameters
    ----------
    title : str
        図から読み取る内容を書いた見出し。
    x_title, y_title : str
        軸の名前と単位。
    height : int
        高さ（px）。

    Returns
    -------
    plotly.graph_objects.Figure
        データを加える前の図。
    """
    fig = go.Figure()
    fig.update_layout(
        title={
            "text": title,
            "font": {"size": 17, "color": INK},
            "x": 0,
            "xref": "paper",
        },
        height=height,
        font={"family": "system-ui, Meiryo, sans-serif", "color": MUTED, "size": 13},
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        margin={"l": 70, "r": 40, "t": 85, "b": 60},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
    )
    axis = {
        "gridcolor": GRID,
        "linecolor": "#c2c2c2",
        "zeroline": False,
        "automargin": True,
    }
    fig.update_xaxes(title=x_title, **axis)
    fig.update_yaxes(title=y_title, **axis)
    return fig


def lines(title, x_title, y_title, series, unit):
    """系列ごとの折れ線を描く。

    Parameters
    ----------
    title, x_title, y_title : str
        見出しと軸の名前。
    series : dict of str to tuple
        系列名から (横の値, 縦の値) への対応。3系列まで。
    unit : str
        縦の値の単位。

    Returns
    -------
    plotly.graph_objects.Figure
        折れ線グラフ。
    """
    fig = base(title, x_title, y_title)
    for (name, (x, y)), (color, dash, symbol) in zip(series.items(), STYLES, strict=False):
        fig.add_scatter(
            x=list(x),
            y=list(y),
            name=name,
            mode="lines+markers",
            line={"color": color, "width": 2, "dash": dash},
            marker={"size": 8, "symbol": symbol},
            hovertemplate=f"{name}<br>%{{x}}<br>%{{y:.4~g}}{unit}<extra></extra>",
            showlegend=len(series) > 1,
        )
    return fig


def bars(title, x_title, names, values, unit):
    """項目ごとの大きさを横棒で比べる。

    Parameters
    ----------
    title, x_title, unit : str
        見出し、横軸の名前、値の単位。
    names, values : sequence
        項目と大きさ。上から順に並べる。

    Returns
    -------
    plotly.graph_objects.Figure
        横棒グラフ。
    """
    values = list(values)
    fig = base(title, x_title, "", 170 + 36 * len(values))
    fig.add_bar(
        x=values,
        y=list(names),
        orientation="h",
        width=0.5,
        marker={"color": BLUE, "cornerradius": 4},
        text=[f"{v:,.4g}{unit}" if v < 1000 else f"{v:,.0f}{unit}" for v in values],
        textposition="outside",
        hovertemplate=f"%{{y}}　%{{x}}{unit}<extra></extra>",
    )
    fig.update_xaxes(range=[0, max([*values, 1e-9]) * 1.18])
    fig.update_yaxes(autorange="reversed", showgrid=False, type="category")
    return fig


def grouped(title, y_title, names, series, unit):
    """項目ごとに、系列の棒を並べて比べる。

    Parameters
    ----------
    title, y_title, unit : str
        見出し、縦軸の名前、値の単位。
    names : sequence of str
        項目。
    series : dict of str to sequence
        系列名から値の並びへの対応。3系列まで。

    Returns
    -------
    plotly.graph_objects.Figure
        縦棒グラフ。
    """
    fig = base(title, "", y_title)
    for (name, values), (color, _, _) in zip(series.items(), STYLES, strict=False):
        fig.add_bar(
            x=list(names),
            y=list(values),
            name=name,
            marker={"color": color, "cornerradius": 4},
            hovertemplate=f"{name}<br>%{{x}}　%{{y:,.4~g}}{unit}<extra></extra>",
        )
    fig.update_layout(barmode="group", bargap=0.35, bargroupgap=0.08)
    fig.update_xaxes(type="category", showgrid=False)
    return fig


def histogram(title, x_title, values, size, unit):
    """値の分布を縦棒で描く。

    Parameters
    ----------
    title, x_title, unit : str
        見出し、横軸の名前、値の単位。
    values : sequence
        値。
    size : float
        一つの区間の幅。0から区切る。

    Returns
    -------
    plotly.graph_objects.Figure
        ヒストグラム。
    """
    fig = base(title, x_title, "条件数", 340)
    fig.add_histogram(
        x=list(values),
        xbins={"start": 0, "size": size},
        marker={"color": BLUE, "line": {"color": "#ffffff", "width": 2}},
        hovertemplate=f"%{{x}}{unit}<br>%{{y}}件<extra></extra>",
    )
    return fig


def heatmap(title, x_title, y_title, table, unit, form=".1f"):
    """二つの条件の組ごとの値を色で示す。

    Parameters
    ----------
    title, x_title, y_title, unit : str
        見出し、軸の名前、値の単位。
    table : pandas.DataFrame
        行と列が条件、中身が値。値がない組は、計画が立たないことを表す。
    form : str
        値の書式。

    Returns
    -------
    plotly.graph_objects.Figure
        計画が立たない組を灰色にした図。
    """
    x, y = [str(v) for v in table.columns], [str(v) for v in table.index]
    fig = base(title, x_title, y_title)
    fig.add_heatmap(
        x=x,
        y=y,
        z=table.values,
        colorscale=RAMP,
        xgap=2,
        ygap=2,
        hoverongaps=False,
        colorbar={"title": unit, "thickness": 14},
        hovertemplate=f"%{{x}}<br>%{{y}}<br>%{{z:{form}}}{unit}<extra></extra>",
    )
    middle = (table.max().max() + table.min().min()) / 2
    for name, row in zip(y, table.values, strict=True):
        for place, amount in zip(x, row, strict=True):
            fig.add_annotation(
                x=place,
                y=name,
                text="不可" if pd.isna(amount) else format(amount, form),
                showarrow=False,
                font={"color": "#ffffff" if amount > middle else INK, "size": 12},
            )
    fig.update_layout(plot_bgcolor="#efefef")
    fig.update_xaxes(showgrid=False, type="category")
    fig.update_yaxes(showgrid=False, type="category")
    return fig


def times(title, x_title, x, seconds, limit=None):
    """規模ごとの求解時間を、縦軸を対数にして描く。

    Parameters
    ----------
    title, x_title : str
        見出しと横軸の名前。
    x, seconds : sequence
        規模と時間（秒）。
    limit : float, optional
        制限時間（秒）。線で示す。

    Returns
    -------
    plotly.graph_objects.Figure
        散布図。
    """
    fig = base(title, x_title, "求解時間（秒、対数）")
    fig.add_scatter(
        x=list(x),
        y=list(seconds),
        mode="markers",
        marker={"color": BLUE, "size": 9, "line": {"color": "#ffffff", "width": 1}},
        hovertemplate="%{x:,}<br>%{y:.3g}秒<extra></extra>",
    )
    if limit:
        fig.add_hline(y=limit, line={"color": MUTED, "dash": "dot"}, annotation_text="制限時間")
    ticks = [0.001, 0.01, 0.1, 1, 10, 100]
    low, high = max(min(seconds), 0.001), max([*seconds, limit or 0])
    span = [math.floor(math.log10(low)), math.ceil(math.log10(high))]
    fig.update_yaxes(type="log", tickvals=ticks, ticktext=[f"{v:g}" for v in ticks], range=span)
    return fig


def export(path, title, tiles, parts, tables=None, images=()):
    """図と元データの表を、一つの HTML にまとめて保存する。

    Parameters
    ----------
    path : pathlib.Path
        保存先。
    title : str
        ページの見出し。
    tiles : list of tuple of str
        冒頭に並べる (項目, 値)。
    parts : dict of str to list
        章の見出しごとの図。
    tables : dict of str to pandas.DataFrame, optional
        末尾に折りたたんで載せる表。
    images : iterable of tuple of (str, pathlib.Path), optional
        数字のすぐ下に埋め込む、(見出し, PNG の場所)。
    """
    body = "".join(
        f'<div class="tile"><span>{escape(k)}</span><strong>{escape(v)}</strong></div>'
        for k, v in tiles
    )
    html, first = [f'<div class="tiles">{body}</div>'], True
    for heading, source in images:
        code = base64.b64encode(source.read_bytes()).decode()
        html.append(
            f'<h2>{escape(heading)}</h2><div class="card">'
            f'<img alt="{escape(heading)}" style="width:100%" src="data:image/png;base64,{code}"></div>'
        )
    for heading, figs in parts.items():
        html.append(f"<h2>{escape(heading)}</h2>")
        for fig in figs:
            chart = fig.to_html(
                full_html=False,
                include_plotlyjs=first,
                config={"displaylogo": False, "responsive": True},
            )
            html.append(f'<div class="card">{chart}</div>')
            first = False
    for name, table in (tables or {}).items():
        content = table.to_html(index=False, na_rep="—", border=0)
        html.append(
            f"<details><summary>{escape(name)}</summary>"
            f'<div class="scroll">{content}</div></details>'
        )
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        '<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{STYLE}</style></head><body><main>"
        f"<h1>{escape(title)}</h1>{''.join(html)}</main></body></html>",
        encoding="utf-8",
    )
