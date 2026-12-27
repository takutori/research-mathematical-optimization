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
    "grid": "需要と外部倉庫の感度",
    "changes": "費用と自社倉庫の広さの感度",
    "value": "1ロットの余裕の価値",
    "safety": "安全在庫と、需要のずれ",
    "scaling": "規模と計算時間",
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


def histogram(values, size, title, x_title, unit):
    """値の分布を縦棒で描く。

    Parameters
    ----------
    values : pandas.Series
        値。
    size : float
        一つの区間の幅。0から区切る。
    title, x_title, unit : str
        見出し、横軸の名前、値の単位。

    Returns
    -------
    plotly.graph_objects.Figure
        ヒストグラム。
    """
    fig = base_figure(title, x_title, "条件数", 340)
    fig.add_histogram(
        x=values,
        xbins={"start": 0, "size": size},
        marker={"color": BLUE, "line": {"color": "#ffffff", "width": 2}},
        hovertemplate=f"%{{x}}{unit}<br>%{{y}}件<extra></extra>",
    )
    return fig


def plot_grid(grid):
    """需要と外部倉庫の枠の組ごとの最小費用を色で示す。

    Parameters
    ----------
    grid : pandas.DataFrame
        感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        計画が立たない組を灰色にした図。
    """
    table = grid.pivot(index="demand", columns="outside", values="cost_kyen") / 1000
    x, y = [f"{v:g}倍" for v in table.columns], [f"{v:g}倍" for v in table.index]
    fig = base_figure(
        "需要が増えるほど、外部倉庫の枠がないと計画が立たない",
        "外部倉庫の枠（基本は80ロット）",
        "需要",
    )
    fig.add_heatmap(
        x=x,
        y=y,
        z=table.values,
        colorscale=RAMP,
        xgap=2,
        ygap=2,
        hoverongaps=False,
        colorbar={"title": "費用<br>（百万円）", "thickness": 14},
        hovertemplate="外部倉庫 %{x}<br>需要 %{y}<br>%{z:.1f}百万円<extra></extra>",
    )
    middle = (table.max().max() + table.min().min()) / 2
    for name, row in zip(y, table.values, strict=True):
        for place, amount in zip(x, row, strict=True):
            fig.add_annotation(
                x=place,
                y=name,
                text="不可" if pd.isna(amount) else f"{amount:.1f}",
                showarrow=False,
                font={"color": "#ffffff" if amount > middle else INK, "size": 12},
            )
    fig.update_layout(plot_bgcolor="#efefef")
    fig.update_xaxes(showgrid=False, type="category")
    fig.update_yaxes(showgrid=False, type="category")
    return fig


def plot_value(value):
    """上限を1ロット広げたときに減る費用を、週ごとに描く。

    Parameters
    ----------
    value : pandas.DataFrame
        1ロットの価値の表。

    Returns
    -------
    plotly.graph_objects.Figure
        代表的な3種類の上限の線。
    """
    chosen = [("通常生産", "西工場"), ("残業生産", "西工場"), ("幹線輸送", "西工場→関西倉庫")]
    top = value["actual_kyen"].max()
    fig = base_figure(
        f"生産の枠は後の週ほど貴重で、最終週の1ロットは{top:.0f}千円の価値がある",
        "週",
        "1ロット広げると減る費用（千円）",
    )
    for order, (kind, place) in enumerate(chosen):
        part = value[(value["kind"] == kind) & (value["place"] == place)]
        add_line(fig, part["week"], part["actual_kyen"], f"{kind} {place}", order, "千円")
    fig.update_xaxes(dtick=1)
    return fig


def plot_scaling(scaling):
    """枝の数ごとの求解時間を描く。

    Parameters
    ----------
    scaling : pandas.DataFrame
        規模を変えた測定結果。

    Returns
    -------
    plotly.graph_objects.Figure
        両対数の散布図。
    """
    fig = base_figure(
        f"枝が{scaling['arcs'].max():,}本でも、求解は{scaling['solve_seconds'].max():.1f}秒で終わる",
        "枝の数（対数）",
        "求解時間（秒、対数）",
    )
    fig.add_scatter(
        x=scaling["arcs"],
        y=scaling["solve_seconds"],
        mode="markers",
        marker={"color": BLUE, "size": 9, "line": {"color": "#ffffff", "width": 1}},
        hovertemplate="枝 %{x:,}本<br>%{y:.3g}秒<extra></extra>",
    )
    xs, ys = [500, 1000, 5000, 10000, 50000], [0.001, 0.01, 0.1, 1]
    fig.update_xaxes(type="log", tickvals=xs, ticktext=[f"{v:,}" for v in xs])
    fig.update_yaxes(type="log", tickvals=ys, ticktext=[f"{v:g}" for v in ys])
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
    cases, changes, safety = data["scenarios"], data["changes"], data["safety"]
    solved = cases[cases["status"] == "最適"]
    failed = cases[cases["status"] == "実行不能"]
    own = changes[changes["change"] == "自社倉庫の広さ"].set_index("value")["cost_kyen"] / 1000
    space = base_figure(
        f"自社倉庫を1.5倍にすると{own[1.0] - own[1.5]:.0f}百万円減るが、その先の効果は小さい",
        "自社倉庫の広さ（基本を1とする倍率）",
        "費用（百万円）",
        360,
    )
    add_line(space, own.index, own, "費用", 0, "百万円")
    kept = base_figure(
        "安全在庫を3倍にしても、不足なしの割合は"
        f"{safety['kept_percent'].iloc[2]:.0f}%から{safety['kept_percent'].iloc[-1]:.0f}%にしか上がらない",
        "安全在庫の合計（ロット）",
        "不足なしで届けられた割合（%）",
        360,
    )
    add_line(kept, safety["safety_lots"], safety["kept_percent"], "割合", 0, "%")
    kept.update_yaxes(range=[0, 100])
    parts = {
        "結果の評価": [
            histogram(
                solved["rule_missing_lots"],
                10,
                f"計画が立つ{len(solved)}条件のうち、現行ルールで不足がないのは"
                f"{(solved['rule_missing_lots'] == 0).sum()}件",
                "現行ルールで届かない量（ロット）",
                "ロット",
            ),
            plot_grid(data["grid"]),
            plot_value(data["value"]),
            space,
            kept,
        ]
    }
    if len(failed):
        parts["インフィージブルの評価"] = [
            histogram(
                failed["short_lots"],
                20,
                f"計画が立たない{len(failed)}件で、足りない量は中央値"
                f"{failed['short_lots'].median():g}ロット",
                "足りない量の最小値（ロット）",
                "ロット",
            ),
            bars(
                list(RELAX),
                [int(failed[f"need_{name}"].notna().sum()) for name in RELAX],
                f"計画が立たない{len(failed)}件のうち、その対応だけで計画が立つ件数",
                "条件数",
                "件",
            ),
        ]
    times = 1000 * cases["response_seconds"]
    parts["計算時間"] = [
        plot_scaling(data["scaling"]),
        histogram(
            times,
            5,
            f"どの条件も{times.max():.0f}ミリ秒以内に回答できる",
            "1条件の応答時間（ミリ秒、原因の診断を含む）",
            "ミリ秒",
        ),
    ]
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
        ("計画が立った条件", f"{len(solved)} / {len(cases)} 件"),
        ("現行ルールで不足がない条件", f"{(solved['rule_missing_lots'] == 0).sum()} 件"),
        ("要望の検算に合格", f"{(solved['audit_ok'].astype(str) == 'True').sum()} / {len(solved)} 件"),
        ("応答時間の最大", f"{1000 * cases['response_seconds'].max():.0f} ミリ秒"),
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
        f"<title>生産・在庫・配送の計画の検証</title><style>{style}</style></head><body><main>"
        f"<h1>生産・在庫・配送の計画の検証</h1>{''.join(parts)}</main></body></html>",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    export(load())
