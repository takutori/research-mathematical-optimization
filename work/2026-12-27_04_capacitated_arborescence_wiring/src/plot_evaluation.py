"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

from html import escape

import pandas as pd
import plotly.graph_objects as go

from .diagnose import RELAX
from .report import AQUA, BLUE, GRID, INK, MUTED, ORANGE
from .solver import ROOT

RAMP = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
STYLES = [
    (BLUE, "solid", "circle"),
    (ORANGE, "dash", "square"),
    (AQUA, "dot", "diamond"),
]
LABELS = {
    "scenarios": "条件ごとの結果",
    "grid": "出力口と電圧降下の感度",
    "changes": "消費電流・定格・通路の費用の感度",
    "margin": "設計の余裕と、電流のばらつき",
    "strength": "係数の大きさと計算時間",
    "scaling": "機器の数と計算時間",
}


def load():
    """保存済みの検証結果を読む。

    Returns
    -------
    dict of str to pandas.DataFrame
        検証名ごとの表。
    """
    return {n: pd.read_csv(ROOT / f"output/evaluation_{n}.csv") for n in LABELS}


def base_figure(title, x_title, y_title, height=400):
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
        title={"text": title, "font": {"size": 17, "color": INK}, "x": 0, "xref": "paper"},
        height=height,
        font={"family": "system-ui, Meiryo, sans-serif", "color": MUTED, "size": 13},
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        margin={"l": 70, "r": 40, "t": 85, "b": 60},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
    )
    axis = {"gridcolor": GRID, "linecolor": "#c2c2c2", "zeroline": False}
    fig.update_xaxes(title=x_title, **axis)
    fig.update_yaxes(title=y_title, **axis)
    return fig


def add_line(fig, x, y, name, order, unit, **options):
    """系列の順番に応じた色と記号で、折れ線を加える。

    Parameters
    ----------
    fig : plotly.graph_objects.Figure
        描画先。
    x, y : sequence
        横と縦の値。
    name : str
        系列名。
    order : int
        色と記号を決める番号。
    unit : str
        縦の値の単位。
    **options
        Scatter に渡す追加の設定。
    """
    color, dash, symbol = STYLES[order]
    fig.add_scatter(
        x=x,
        y=y,
        name=name,
        mode="lines+markers",
        line={"color": color, "width": 2, "dash": dash},
        marker={"size": 8, "symbol": symbol},
        hovertemplate=f"{name}<br>%{{x}}<br>%{{y:.4~g}}{unit}<extra></extra>",
        **options,
    )


def bars(names, values, title, x_title, unit):
    """項目ごとの大きさを横棒で比べる。

    Parameters
    ----------
    names, values : sequence
        項目と大きさ。上から順に並べる。
    title, x_title, unit : str
        見出し、横軸の名前、値の単位。

    Returns
    -------
    plotly.graph_objects.Figure
        横棒グラフ。
    """
    fig = base_figure(title, x_title, "", 170 + 42 * len(names))
    fig.add_bar(
        x=list(values),
        y=list(names),
        orientation="h",
        width=0.5,
        marker={"color": BLUE, "cornerradius": 4},
        text=[f"{v:g}{unit}" for v in values],
        textposition="outside",
        hovertemplate=f"%{{y}}　%{{x}}{unit}<extra></extra>",
    )
    fig.update_xaxes(range=[0, max(values) * 1.15])
    fig.update_yaxes(autorange="reversed", showgrid=False, type="category")
    return fig


def counts(values, title, x_title):
    """整数の値ごとの条件数を縦棒で描く。

    Parameters
    ----------
    values : pandas.Series
        整数の値。
    title, x_title : str
        見出しと横軸の名前。

    Returns
    -------
    plotly.graph_objects.Figure
        縦棒グラフ。
    """
    table = values.value_counts().sort_index()
    fig = base_figure(title, x_title, "条件数", 340)
    fig.add_bar(
        x=table.index,
        y=table.values,
        width=0.6,
        marker={"color": BLUE, "cornerradius": 4},
        hovertemplate="%{x}<br>%{y}件<extra></extra>",
    )
    fig.update_xaxes(dtick=1)
    return fig


def plot_grid(grid):
    """出力口と電圧降下の組ごとの最小費用を色で示す。

    Parameters
    ----------
    grid : pandas.DataFrame
        感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        配線できない組を灰色にした図。
    """
    table = grid.pivot(index="max_drop_v", columns="ports", values="cost_kyen")
    fig = base_figure(
        "電圧降下の余裕を広げる方が、出力口を7口より増やすより効く",
        "制御盤の出力口",
        "電圧降下の上限（V）",
    )
    fig.add_heatmap(
        x=table.columns,
        y=table.index,
        z=table.values,
        text=[["不可" if pd.isna(v) else f"{v:.0f}" for v in row] for row in table.values],
        colorscale=RAMP,
        xgap=2,
        ygap=2,
        hoverongaps=False,
        colorbar={"title": "費用<br>（千円）", "thickness": 14},
        hovertemplate="%{x}口<br>%{y}V<br>%{z}千円<extra></extra>",
    )
    middle = (table.max().max() + table.min().min()) / 2
    for y, row in table.iterrows():
        for x, value in row.items():
            fig.add_annotation(
                x=x,
                y=y,
                text="不可" if pd.isna(value) else f"{value:.0f}",
                showarrow=False,
                font={"color": "#ffffff" if value > middle else INK, "size": 12},
            )
    fig.update_layout(plot_bgcolor="#efefef")
    fig.update_xaxes(showgrid=False, dtick=1)
    fig.update_yaxes(showgrid=False, dtick=0.5)
    return fig


def plot_change(changes, name, title, x_title):
    """一つの条件を変えたときの最小費用を描く。

    Parameters
    ----------
    changes : pandas.DataFrame
        感度分析の結果。
    name, title, x_title : str
        変えた条件、見出し、横軸の名前。

    Returns
    -------
    plotly.graph_objects.Figure
        配線できる範囲の費用の線と、できない範囲の印。
    """
    rows = changes[changes["change"] == name]
    done, lost = rows[rows["cost_kyen"].notna()], rows[rows["cost_kyen"].isna()]
    fig = base_figure(title, x_title, "費用（千円）", 360)
    add_line(fig, done["value"], done["cost_kyen"], "最小費用", 0, "千円")
    if len(lost):
        fig.add_scatter(
            x=lost["value"],
            y=[done["cost_kyen"].min()] * len(lost),
            mode="markers",
            name="配線できない（縦の位置に意味はない）",
            marker={"symbol": "x", "size": 11, "color": ORANGE},
            hovertemplate="%{x}<br>配線できない<extra></extra>",
        )
    fig.update_xaxes(tickvals=rows["value"])
    return fig


def plot_margin(margin):
    """設計の余裕ごとに、電流がばらついても上限を守れる割合を描く。

    Parameters
    ----------
    margin : pandas.DataFrame
        頑健さの検証結果。

    Returns
    -------
    plotly.graph_objects.Figure
        出力口の数ごとの線。
    """
    rows = margin[margin["ports"] == 8].set_index("margin_percent")
    fig = base_figure(
        f"8口なら、10%の余裕で設計しても費用は同じ{rows['cost_kyen'][10]:.0f}千円で、"
        f"{rows['kept_percent'][10]:.0f}%の場合に上限を守れる",
        "設計に使う電流の割り増し（%）",
        "上限を守れた割合（%）",
    )
    for order, (ports, part) in enumerate(margin.groupby("ports")):
        part = part[part["kept_percent"].notna()]
        add_line(
            fig, part["margin_percent"], part["kept_percent"], f"出力口{ports}口", order, "%"
        )
    fig.update_yaxes(range=[0, 105])
    return fig


def plot_strength(table, value, title, y_title, unit, log=False):
    """係数の大きさによる違いを、配置ごとに並べて描く。

    Parameters
    ----------
    table : pandas.DataFrame
        定式化の比較結果。
    value : str
        縦軸に使う列。
    title, y_title, unit : str
        見出し、縦軸の名前、単位。
    log : bool
        縦軸を対数にするか。

    Returns
    -------
    plotly.graph_objects.Figure
        配置ごとの二つの点を結んだ図。
    """
    fig = base_figure(title, "機器の配置（20台、8通り）", y_title, 380)
    wide = table.pivot(index="layout", columns="formulation", values=value)
    for layout, row in wide.iterrows():
        fig.add_scatter(
            x=[layout + 1] * 2,
            y=list(row),
            mode="lines",
            line={"color": "#c2c2c2", "width": 2},
            hoverinfo="skip",
            showlegend=False,
        )
    for order, name in enumerate(("小さくした係数", "元の係数")):
        color, _, symbol = STYLES[order]
        fig.add_scatter(
            x=wide.index + 1,
            y=wide[name],
            mode="markers",
            name=name,
            marker={"color": color, "symbol": symbol, "size": 10},
            hovertemplate=f"{name}<br>%{{y:.3~g}}{unit}<extra></extra>",
        )
    fig.update_xaxes(dtick=1)
    if log:
        ticks = [0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5]
        fig.update_yaxes(type="log", tickvals=ticks, ticktext=[f"{t:g}" for t in ticks])
    return fig


def plot_scaling(scaling):
    """機器の数ごとの求解時間を、一件ずつの点と中央値の線で描く。

    Parameters
    ----------
    scaling : pandas.DataFrame
        規模を変えた測定結果。

    Returns
    -------
    plotly.graph_objects.Figure
        打切りを別の印にした図。
    """
    done = scaling[scaling["seconds"].notna()]
    middle = done.groupby("devices")["seconds"].median()
    fig = base_figure(
        f"求解時間の中央値は、{middle.index[0]}台の{middle.iloc[0]:.2g}秒から"
        f"{middle.index[-1]}台の{middle.iloc[-1]:.2g}秒へ延びる",
        "機器の数",
        "求解時間（秒、対数）",
    )
    add_line(fig, middle.index, middle, "中央値", 0, "秒")
    for status, symbol, color in (
        ("最適", "circle-open", BLUE),
        ("実行不能", "square-open", MUTED),
        ("打切り", "x", ORANGE),
    ):
        part = done[done["status"] == status]
        if len(part):
            fig.add_scatter(
                x=part["devices"],
                y=part["seconds"],
                mode="markers",
                name=f"1件ごと（{status}）",
                marker={"symbol": symbol, "color": color, "size": 8},
                hovertemplate=f"%{{x}}台<br>%{{y:.3g}}秒<br>{status}<extra></extra>",
            )
    ticks = [0.001, 0.01, 0.1, 1, 10]
    fig.update_xaxes(tickvals=sorted(done["devices"].unique()))
    fig.update_yaxes(type="log", tickvals=ticks, ticktext=[f"{t:g}" for t in ticks])
    return fig


def figures(data):
    """報告に載せる図を、章ごとに順に作る。

    Parameters
    ----------
    data : dict of str to pandas.DataFrame
        load の戻り値。

    Returns
    -------
    dict of str to list
        章の見出しごとの図。
    """
    cases, changes, strength = data["scenarios"], data["changes"], data["strength"]
    solved = cases[cases["status"] == "最適"]
    failed = cases[cases["status"] == "実行不能"]
    current = changes[changes["change"] == "消費電流の倍率"].set_index("value")["cost_kyen"]
    strength = strength.assign(
        gap=100 * (1 - strength["relaxed_kyen"] / strength["cost_kyen"])
    )
    gap = strength.groupby("formulation")["gap"].median()
    pace = strength.pivot(index="layout", columns="formulation", values="seconds")
    times = cases["response_seconds"]
    needs = {
        f"{name}だけを緩める": int(failed[f"need_{name}"].notna().sum())
        for name in RELAX
    }
    parts = {
        "結果の評価": [
            counts(
                solved["rule_missing"],
                f"全台を配線できる{len(solved)}条件のうち、現行ルールで全台をつなげたのは"
                f"{(solved['rule_missing'] == 0).sum()}件",
                "現行ルールでつなげなかった機器の数（24台中）",
            ),
            plot_grid(data["grid"]),
            plot_change(
                changes,
                "消費電流の倍率",
                f"消費電流が10%増えると、費用は{current[1.1] / current[1.0] - 1:.0%}増える",
                "消費電流の倍率",
            ),
            plot_change(
                changes,
                "1系統の電流の上限",
                "コネクタの定格を16Aより上げても、費用は下がらない",
                "1系統の電流の上限（A）",
            ),
            plot_margin(data["margin"]),
        ]
    }
    if len(failed):
        parts["インフィージブルの評価"] = [
            bars(
                failed["cause"].value_counts().index,
                failed["cause"].value_counts().values,
                f"配線できない{len(failed)}件の原因",
                "条件数",
                "件",
            ),
            bars(
                list(needs),
                list(needs.values()),
                f"配線できない{len(failed)}件のうち、一つの条件を緩めれば配線できる件数",
                "条件数",
                "件",
            ),
        ]
    parts["計算時間"] = [
        plot_strength(
            strength,
            "gap",
            f"係数を小さくすると、線形緩和と最適値の差が中央値で{gap['元の係数']:.0f}%から"
            f"{gap['小さくした係数']:.0f}%に縮む",
            "線形緩和と最適値の差（%）",
            "%",
        ),
        plot_strength(
            strength,
            "seconds",
            f"求解は中央値で{(pace['元の係数'] / pace['小さくした係数']).median():.1f}倍速くなる",
            "求解時間（秒、対数）",
            "秒",
            log=True,
        ),
        plot_scaling(data["scaling"]),
    ]
    fig = base_figure(
        f"条件の95%は{times.quantile(0.95):.1f}秒以内に回答できる",
        "1条件の応答時間（秒、原因の診断を含む）",
        "条件数",
        340,
    )
    fig.add_histogram(
        x=times,
        nbinsx=30,
        marker={"color": BLUE, "line": {"color": "#ffffff", "width": 2}},
        hovertemplate="%{x}秒<br>%{y}件<extra></extra>",
    )
    parts["計算時間"].append(fig)
    return parts


def export(data):
    """全図と元データの表を、一つの HTML にまとめて保存する。

    Parameters
    ----------
    data : dict of str to pandas.DataFrame
        load の戻り値。

    Returns
    -------
    pathlib.Path
        保存先。
    """
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    tiles = [
        ("全台を配線できた条件", f"{len(solved)} / {len(cases)} 件"),
        ("現行ルールで全台をつなげた条件", f"{(cases['rule_missing'] == 0).sum()} 件"),
        ("上限の検算に合格", f"{(solved['audit_ok'].astype(str) == 'True').sum()} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    body = "".join(
        f'<div class="tile"><span>{escape(k)}</span><strong>{escape(v)}</strong></div>'
        for k, v in tiles
    )
    parts, first = [f'<div class="tiles">{body}</div>'], True
    for heading, figs in figures(data).items():
        parts.append(f"<h2>{escape(heading)}</h2>")
        for fig in figs:
            chart = fig.to_html(
                full_html=False,
                include_plotlyjs=first,
                config={"displaylogo": False, "responsive": True},
            )
            parts.append(f'<div class="card">{chart}</div>')
            first = False
    parts.append("<h2>元データ</h2>")
    for name, table in data.items():
        content = table.to_html(index=False, na_rep="—", border=0)
        parts.append(
            f"<details><summary>{LABELS[name]}</summary>"
            f'<div class="scroll">{content}</div></details>'
        )
    style = """
body{margin:0;background:#f9f9f9;color:#191919;font:15px/1.7 system-ui,Meiryo,sans-serif}
main{max-width:960px;margin:auto;padding:32px 20px}h1{font-size:26px}h2{font-size:20px;margin-top:40px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.tile,.card,details{background:#fff;border:1px solid #e7e7e7;border-radius:8px;padding:14px}
.tile span{display:block;color:#666}.tile strong{font-size:24px;font-weight:600}
.card,details{margin-top:14px}summary{cursor:pointer}.scroll{overflow:auto;max-height:420px}
table{border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:4px 10px;border-bottom:1px solid #e7e7e7;text-align:right;white-space:nowrap}
"""
    path = ROOT / "output/evaluation.html"
    path.write_text(
        '<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>渡り配線の検証</title><style>{style}</style></head><body><main>"
        f"<h1>渡り配線の検証</h1>{''.join(parts)}</main></body></html>",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    export(load())
