"""検証結果の CSV から、計算時間・結果・実行不能のグラフを作る。"""

from collections import Counter
from html import escape

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .solver import ROOT

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
RAMP = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
STYLES = [
    (BLUE, "solid", "circle"),
    (ORANGE, "dash", "square"),
    (AQUA, "dot", "diamond"),
]
LABELS = {
    "scenarios": "条件ごとの結果",
    "grid": "予算と職員の感度",
    "drivers": "上限を緩めた効果",
    "changes": "物価と点検結果の感度",
    "resources": "資源の種類と計算量",
    "tightness": "上限の厳しさと計算時間",
    "scaling": "橋の数と計算時間",
}


def load():
    """保存済みの検証結果を読む。

    Returns
    -------
    dict of str to pandas.DataFrame
        検証名ごとの表。
    """
    return {n: pd.read_csv(ROOT / f"output/evaluation_{n}.csv") for n in LABELS}


def base_figure(title, x_title, y_title, height=420):
    """共通の書式を設定した空の図を作る。

    Parameters
    ----------
    title : str
        図から読み取る内容を書いた見出し。
    x_title : str
        横軸の名前と単位。
    y_title : str
        縦軸の名前と単位。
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
        margin={"l": 70, "r": 40, "t": 80, "b": 60},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
    )
    axis = {"gridcolor": GRID, "linecolor": "#c2c2c2", "zeroline": False}
    fig.update_xaxes(title=x_title, **axis)
    fig.update_yaxes(title=y_title, **axis)
    return fig


def add_line(fig, x, y, name, order, unit="", **options):
    """系列の順番に応じた色と記号で、折れ線を加える。

    Parameters
    ----------
    fig : plotly.graph_objects.Figure
        描画先。
    x : sequence
        横の値。
    y : sequence
        縦の値。
    name : str
        系列名。
    order : int
        色と記号を決める系列の番号。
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


def histogram(values, size, title, x_title, unit, start=0):
    """一つの量の分布を描く。

    Parameters
    ----------
    values : pandas.Series
        描く値。
    size : float
        区間の幅。
    title : str
        見出し。
    x_title : str
        横軸の名前。
    unit : str
        横の値の単位。
    start : float
        最初の区間の左端。

    Returns
    -------
    plotly.graph_objects.Figure
        ヒストグラム。
    """
    fig = base_figure(title, x_title, "条件数", 340)
    fig.add_histogram(
        x=values,
        xbins={
            "start": start,
            "end": start + size * (int((values.max() - start) // size) + 1),
            "size": size,
        },
        marker={"color": BLUE, "line": {"color": "#ffffff", "width": 2}},
        hovertemplate=f"%{{x}}{unit}<br>%{{y}}件<extra></extra>",
    )
    return fig


def bars(names, values, title, x_title, unit):
    """項目ごとの大きさを横棒で比べる。

    Parameters
    ----------
    names : sequence of str
        項目。上から順に並べる。
    values : sequence of float
        大きさ。
    title : str
        見出し。
    x_title : str
        横軸の名前。
    unit : str
        値の単位。

    Returns
    -------
    plotly.graph_objects.Figure
        横棒グラフ。
    """
    fig = base_figure(title, x_title, "", 160 + 42 * len(names))
    fig.add_bar(
        x=list(values),
        y=list(names),
        orientation="h",
        width=0.5,
        marker={"color": BLUE, "cornerradius": 4},
        text=[f"{v:.0f}{unit}" for v in values],
        textposition="outside",
        hovertemplate=f"%{{y}}　%{{x}}{unit}<extra></extra>",
    )
    fig.update_xaxes(range=[0, max(values) * 1.15])
    fig.update_yaxes(autorange="reversed", showgrid=False, type="category")
    return fig


def plot_grid(grid):
    """予算と職員の組ごとの最小費用を色で示す。

    Parameters
    ----------
    grid : pandas.DataFrame
        予算と職員の感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        計画できない組を灰色にした図。
    """
    table = grid.pivot(index="staff", columns="budget", values="cost_myen")
    fig = base_figure(
        "予算か職員の片方が足りないと、もう片方を増やしても計画できない",
        "年度ごとの予算（百万円）",
        "年度ごとの職員（人日）",
    )
    fig.add_heatmap(
        x=table.columns,
        y=table.index,
        z=table.values,
        colorscale=RAMP,
        xgap=2,
        ygap=2,
        hoverongaps=False,
        colorbar={"title": "10年の費用<br>（百万円）", "thickness": 14},
        hovertemplate="予算 %{x}<br>職員 %{y}<br>%{z}百万円<extra></extra>",
    )
    fig.update_layout(plot_bgcolor="#efefef")
    fig.update_xaxes(showgrid=False, dtick=10)
    fig.update_yaxes(showgrid=False, dtick=10)
    return fig


def plot_change(changes, name, title, x_title):
    """一つの条件を変えたときの最小費用を描く。

    Parameters
    ----------
    changes : pandas.DataFrame
        物価と点検結果の感度分析の結果。
    name : str
        変えた条件。
    title : str
        見出し。
    x_title : str
        横軸の名前。

    Returns
    -------
    plotly.graph_objects.Figure
        計画できる範囲の費用の線と、できない範囲の印。
    """
    rows = changes[changes["change"] == name]
    done = rows[rows["cost_myen"].notna()]
    lost = rows[rows["cost_myen"].isna()]
    fig = base_figure(title, x_title, "10年の費用（百万円）", 380)
    add_line(
        fig, done["value"], done["cost_myen"], "最小費用", 0, "百万円", showlegend=False
    )
    low = done["cost_myen"].min()
    fig.add_scatter(
        x=lost["value"],
        y=[low] * len(lost),
        mode="markers",
        name="計画できない（縦の位置に意味はない）",
        marker={"symbol": "x", "size": 11, "color": ORANGE},
        hovertemplate="%{x}<br>計画できない<extra></extra>",
        showlegend=True,
    )
    fig.update_xaxes(tickvals=rows["value"])
    return fig


def plot_resources(table):
    """資源の種類と、動的計画法・Gurobi の計算時間を描く。

    Parameters
    ----------
    table : pandas.DataFrame
        資源を増やした測定結果。

    Returns
    -------
    plotly.graph_objects.Figure
        解き終えた点の線と、動的計画法が打ち切られた点の印。
    """
    done = table[table["dp_status"] != "打切り"]
    stopped = table[table["dp_status"] == "打切り"]
    fig = base_figure(
        f"動的計画法は{stopped['resources'].min()}種類で時間切れ、"
        f"Gurobi は{table['resources'].max()}種類でも{table['seconds'].iloc[-1]:.1f}秒",
        "資源の種類",
        "計算時間（秒、対数）",
    )
    add_line(fig, done["resources"], done["dp_seconds"], "動的計画法", 1, "秒")
    fig.add_scatter(
        x=stopped["resources"],
        y=stopped["dp_seconds"],
        mode="markers",
        name="動的計画法（打切り）",
        marker={"symbol": "x", "size": 10, "color": ORANGE},
        hovertemplate="%{x}種類<br>%{y:.1f}秒で打切り<extra></extra>",
    )
    add_line(fig, table["resources"], table["seconds"], "Gurobi", 0, "秒")
    ticks = [0.001, 0.01, 0.1, 1, 10]
    fig.update_yaxes(type="log", tickvals=ticks, ticktext=[f"{t:g}" for t in ticks])
    return fig


def plot_spread(table, key, value, title, x_title, y_title, unit, names=str):
    """データを作り直した測定の、中央値と幅を描く。

    Parameters
    ----------
    table : pandas.DataFrame
        測定結果。
    key : str
        横軸に使う列。
    value : str
        縦軸に使う列。
    title : str
        見出し。
    x_title : str
        横軸の名前。
    y_title : str
        縦軸の名前。
    unit : str
        縦の値の単位。
    names : callable
        横の値を目盛りの文字にする関数。

    Returns
    -------
    plotly.graph_objects.Figure
        中央値の線と、最小・最大の幅。
    """
    stats = table.groupby(key)[value].agg(["median", "min", "max"])
    fig = base_figure(title, x_title, y_title, 380)
    add_line(
        fig,
        [names(v) for v in stats.index],
        stats["median"],
        "中央値",
        0,
        unit,
        showlegend=False,
        error_y={
            "type": "data",
            "symmetric": False,
            "array": stats["max"] - stats["median"],
            "arrayminus": stats["median"] - stats["min"],
            "thickness": 1,
        },
    )
    fig.update_xaxes(type="category")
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
    cases, drivers = data["scenarios"], data["drivers"]
    failed = cases[cases["status"] != "最適"]
    times = cases["response_ms"] / 1000
    relaxed = drivers[drivers["change"] == "10%緩める"]
    best = relaxed.loc[relaxed["saving"].idxmax()]
    reasons = failed["reason"].value_counts()
    conflicts = Counter(
        name for text in failed["conflict"].dropna() for name in text.split()
    )
    order = sorted(conflicts, key=lambda n: -conflicts[n])[:8]
    extra = failed["extra_予算"].dropna()
    price = data["changes"][data["changes"]["change"] == "物価の倍率"]
    price = price.set_index("value")["cost_myen"]
    return {
        "結果の評価": [
            histogram(
                cases["rule_closed"],
                1,
                f"悪い橋から直す現行ルールでは、中央値で{cases['rule_closed'].median():.0f}橋が通行止めになる",
                "10年の間に通行止めになる橋の数（20橋中）",
                "橋",
                -0.5,
            ),
            bars(
                relaxed["kind"],
                relaxed["saving"],
                f"{best['kind']}の上限を10%緩めると、最も大きく{best['saving']:.0f}百万円下がる",
                "10年の費用の減少（百万円）",
                "百万円",
            ),
            plot_grid(data["grid"]),
            plot_change(
                data["changes"],
                "物価の倍率",
                f"工費が10%上がると、10年の費用は{price[1.1] / price[1] - 1:.0%}増える",
                "工費の倍率",
            ),
            plot_change(
                data["changes"],
                "残り年数が2年縮む橋の数",
                "点検で6橋の残り年数が2年縮むと、計画できなくなる",
                "残り年数が2年縮む橋の数",
            ),
        ],
        "資源の種類と計算量": [
            plot_resources(data["resources"]),
        ],
        "インフィージブルの評価": [
            bars(
                reasons.index,
                reasons.values,
                f"計画できない{len(failed)}件の原因",
                "条件数",
                "件",
            ),
            bars(
                order,
                [conflicts[n] for n in order],
                f"矛盾する上限の組には、{order[0]}がいちばん多く現れる（数字は年度）",
                "矛盾の組に含まれた条件数",
                "件",
            ),
            histogram(
                extra,
                25,
                f"{len(extra)}件は、特定の年度の予算を足すだけで計画できる",
                "必要な予算の追加（百万円、10年の合計）",
                "百万円",
            ),
        ],
        "計算時間": [
            histogram(
                times,
                0.5,
                f"条件の95%は{np.percentile(times, 95):.1f}秒以内に回答できる",
                "1条件の応答時間（秒、原因の診断を含む）",
                "秒",
            ),
            plot_spread(
                data["scaling"],
                "bridges",
                "seconds",
                f"25橋でも最大{data['scaling']['seconds'].max():.1f}秒で解ける",
                "橋の数",
                "求解時間（秒）",
                "秒",
            ),
            plot_spread(
                data["tightness"],
                "rate",
                "seconds",
                "上限に余裕があると、すぐに解ける",
                "計画できる最小の上限に対する倍率",
                "求解時間（秒）",
                "秒",
            ),
            plot_spread(
                data["tightness"],
                "rate",
                "lp_gap_percent",
                "上限がきついほど、線形緩和の下界が最適値から離れる",
                "計画できる最小の上限に対する倍率",
                "線形緩和との差（%）",
                "%",
            ),
        ],
    }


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
    met = ((cases["rule_closed"] == 0) & (cases["rule_short"] == 0)).sum()
    tiles = [
        ("計画できた条件", f"{len(solved)} / {len(cases)} 件"),
        ("現行ルールで全橋を守れた条件", f"{met} 件"),
        ("制約の検算に合格", f"{len(solved)} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_ms'].max() / 1000:.1f} 秒"),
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
        f"<title>橋の補修計画の検証</title><style>{style}</style></head><body><main>"
        f"<h1>橋の補修計画の検証</h1>{''.join(parts)}</main></body></html>",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    export(load())
