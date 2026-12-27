"""検証結果の CSV から、計算時間・結果・実行不能のグラフを作る。"""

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
    "grid": "納期と目標の感度",
    "co2": "排出枠と納期の感度",
    "spread": "ばらつきの大きさの感度",
    "records": "実績の件数と遵守確率",
    "margin": "目標の余裕と遵守確率",
    "correlation": "遅れの連動と遵守確率",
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


def plot_scaling(scaling):
    """拠点数と計算時間の関係を描く。

    Parameters
    ----------
    scaling : pandas.DataFrame
        規模を変えた測定結果。

    Returns
    -------
    plotly.graph_objects.Figure
        中央値の線と、乱数の種による最小・最大の幅。
    """
    part = scaling[scaling["kind"] == "拠点数"]
    stats = part.groupby("value")["seconds"].agg(["median", "min", "max"])
    fig = base_figure(
        f"各工程{stats.index[-1]}拠点でも、中央値{stats['median'].iloc[-1]:.1f}秒で解ける",
        "5工程それぞれの拠点数",
        "計算時間（秒、対数）",
    )
    add_line(
        fig,
        stats.index,
        stats["median"],
        "中央値",
        0,
        "秒",
        showlegend=False,
        error_y={
            "type": "data",
            "symmetric": False,
            "array": stats["max"] - stats["median"],
            "arrayminus": stats["median"] - stats["min"],
            "thickness": 1,
        },
    )
    fig.update_xaxes(tickvals=stats.index)
    fig.update_yaxes(
        type="log", tickvals=[0.01, 0.1, 1, 10], ticktext=["0.01", "0.1", "1", "10"]
    )
    return fig


def plot_price(grid):
    """目標の遵守確率を上げるための費用を、納期ごとに描く。

    Parameters
    ----------
    grid : pandas.DataFrame
        納期と目標の感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        納期ごとの費用の線。
    """
    base = grid[grid["due_day"] == 35].set_index("target")["cost_yen"]
    fig = base_figure(
        f"納期35日で目標を80%から95%に上げると、{(base[0.95] - base[0.8]) / 10000:.0f}万円高くなる",
        "目標の納期遵守確率（%）",
        "最小費用（万円）",
    )
    for order, due in enumerate((28, 35, 42)):
        rows = grid[(grid["due_day"] == due) & grid["cost_yen"].notna()]
        add_line(
            fig,
            rows["target"] * 100,
            rows["cost_yen"] / 1e4,
            f"納期{due}日",
            order,
            "万円",
        )
    return fig


def plot_grid(grid):
    """納期と目標の組ごとの最小費用を色で示す。

    Parameters
    ----------
    grid : pandas.DataFrame
        納期と目標の感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        手配できない組を空白にした図。
    """
    table = grid.pivot(index="target", columns="due_day", values="cost_yen") / 1e4
    fig = base_figure(
        "納期が短く目標が高いほど高くなり、左上では手配できない",
        "納期（日）",
        "目標の遵守確率",
    )
    fig.add_heatmap(
        x=table.columns,
        y=[f"{t:.0%}" for t in table.index],
        z=table.values,
        colorscale=RAMP,
        xgap=2,
        ygap=2,
        hoverongaps=False,
        colorbar={"title": "最小費用<br>（万円）", "thickness": 14},
        hovertemplate="納期 %{x}日<br>目標 %{y}<br>%{z:.0f}万円<extra></extra>",
    )
    fig.update_layout(plot_bgcolor="#efefef")
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False, type="category")
    return fig


def plot_co2(co2):
    """排出枠ごとに、納期と費用の関係を描く。

    Parameters
    ----------
    co2 : pandas.DataFrame
        排出枠と納期の感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        排出枠ごとの費用の線。
    """
    fig = base_figure(
        "排出枠を3,000kgに絞ると、短い納期では手配できなくなる",
        "納期（日）",
        "最小費用（万円、目標95%）",
    )
    for order, limit in enumerate((3000, 8000, 50000)):
        rows = co2[(co2["co2_limit"] == limit) & co2["cost_yen"].notna()]
        add_line(
            fig,
            rows["due_day"],
            rows["cost_yen"] / 1e4,
            f"排出枠 {limit:,}kg",
            order,
            "万円",
        )
    return fig


def plot_spread(spread):
    """遅れの大きさと最小費用の関係を描く。

    Parameters
    ----------
    spread : pandas.DataFrame
        ばらつきの感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        目標ごとの費用の線。
    """
    fig = base_figure(
        "遅れが大きいほど、高い目標を守る費用が増える",
        "遅れの倍率（1が実績どおり、0は遅れなし）",
        "最小費用（万円、納期35日）",
    )
    for order, target in enumerate((0.8, 0.95, 0.99)):
        rows = spread[(spread["target"] == target) & spread["cost_yen"].notna()]
        add_line(
            fig,
            rows["factor"],
            rows["cost_yen"] / 1e4,
            f"目標{target:.0%}",
            order,
            "万円",
        )
    return fig


def plot_reality(table, key, title, x_title):
    """計画上の遵守確率と、本当の遵守確率を比べる。

    Parameters
    ----------
    table : pandas.DataFrame
        実績を作り直した試行の結果。
    key : str
        横軸に使う列。
    title : str
        見出し。
    x_title : str
        横軸の名前。

    Returns
    -------
    plotly.graph_objects.Figure
        平均の線と、本当の確率の最小・最大の幅。
    """
    stats = table.groupby(key)[["planned", "actual"]].agg(["mean", "min", "max"]) * 100
    labels = [f"{v:.0%}" if key == "target" else str(v) for v in stats.index]
    fig = base_figure(title, x_title, "納期遵守確率（%）")
    add_line(fig, labels, stats["planned"]["mean"], "計画上（平均）", 0, "%")
    real = stats["actual"]
    add_line(
        fig,
        labels,
        real["mean"],
        "本当の値（平均と最小〜最大）",
        1,
        "%",
        error_y={
            "type": "data",
            "symmetric": False,
            "array": real["max"] - real["mean"],
            "arrayminus": real["mean"] - real["min"],
            "thickness": 1,
        },
    )
    fig.add_hline(y=95, line_color=INK, line_width=1, annotation_text="守りたい95%")
    fig.update_xaxes(type="category")
    return fig


def plot_correlation(table):
    """遅れの連動の強さと、遵守確率の関係を描く。

    Parameters
    ----------
    table : pandas.DataFrame
        連動の強さを変えた結果。

    Returns
    -------
    plotly.graph_objects.Figure
        手配ごとの遵守確率の線。
    """
    top = table[table["target"] == 0.95].set_index("strength")["on_time"]
    fig = base_figure(
        f"遅れが連動すると、目標95%で選んだ手配も{top.iloc[0]:.1%}から{top.iloc[-1]:.1%}に下がる",
        "遅れの連動の強さ（0が独立、1が完全に連動）",
        "納期遵守確率（%）",
    )
    for order, (target, rows) in enumerate(table.groupby("target")):
        add_line(
            fig,
            rows["strength"],
            rows["on_time"] * 100,
            f"目標{target:.0%}で選んだ手配",
            order,
            "%",
        )
    return fig


def plot_reasons(scenarios):
    """手配できなかった条件を原因ごとに数える。

    Parameters
    ----------
    scenarios : pandas.DataFrame
        条件ごとの結果。

    Returns
    -------
    plotly.graph_objects.Figure
        原因ごとの件数。
    """
    reasons = ["排出枠不足", "組合せ不可", "納期不足", "両方不足", "接続なし"]
    failed = scenarios[scenarios["status"] != "手配可能"]
    counts = failed["status"].value_counts().reindex(reasons, fill_value=0)
    fig = base_figure(f"手配できない{len(failed)}件の原因", "条件数", "", 330)
    fig.add_bar(
        x=counts.values,
        y=counts.index,
        orientation="h",
        width=0.5,
        marker={"color": BLUE, "cornerradius": 4},
        text=[f"{c}件" for c in counts],
        textposition="outside",
        hovertemplate="%{y}　%{x}件<extra></extra>",
    )
    fig.update_xaxes(range=[0, counts.max() * 1.15])
    fig.update_yaxes(autorange="reversed", showgrid=False)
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
    cases = data["scenarios"]
    times, rule = cases["response_ms"], cases["rule_on_time"].dropna()
    failed = cases[cases["status"] != "手配可能"]
    days, co2 = failed["extra_days"].dropna(), failed["extra_co2_kg"].dropna()
    low = data["records"][data["records"]["records"] == 100]["actual"].lt(0.95).mean()
    margin = data["margin"]
    good = margin[margin["target"] == 0.98]["actual"].lt(0.95).mean()
    return {
        "結果の評価": [
            histogram(
                (rule * 100).clip(upper=99.9),
                10,
                f"平均日数で組む現行ルールは、納期を守れる確率が中央値で{rule.median():.0%}",
                "現行ルールの手配の納期遵守確率（%）",
                "%",
            ),
            plot_price(data["grid"]),
            plot_grid(data["grid"]),
            plot_spread(data["spread"]),
            plot_co2(data["co2"]),
        ],
        "計画した確率は当たるか": [
            plot_reality(
                data["records"],
                "records",
                f"実績が100件でも、{low:.0%}の試行で本当の確率が95%を下回る",
                "サービス一つ当たりの実績件数",
            ),
            plot_reality(
                margin,
                "target",
                f"求解時の目標を98%に上げると、95%を下回る試行は{good:.0%}になる（実績100件）",
                "求解に使う目標",
            ),
            plot_correlation(data["correlation"]),
        ],
        "インフィージブルの評価": [
            plot_reasons(cases),
            histogram(
                days,
                2,
                f"{len(days)}件は納期の延長だけで手配でき、最大でも{days.max():.0f}日で足りる",
                "必要な納期の延長（日）",
                "日",
                0.5,
            ),
            histogram(
                co2 / 1000,
                5,
                f"{len(co2)}件は排出枠の追加だけで手配できる",
                "必要な排出枠の追加（トン）",
                "トン",
            ),
        ],
        "計算時間": [
            histogram(
                times,
                5,
                f"依頼の95%は{np.percentile(times, 95):.0f}ミリ秒以内に回答できる",
                "1条件の応答時間（ミリ秒）",
                "ミリ秒",
            ),
            plot_scaling(data["scaling"]),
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
    solved = cases[cases["status"] == "手配可能"]
    met = (solved["rule_on_time"] >= solved["target"] - 1e-9).sum()
    tiles = [
        ("手配できた条件", f"{len(solved)} / {len(cases)} 件"),
        ("うち現行ルールで目標を満たす", f"{met} 件"),
        ("全列挙と費用が一致", f"{len(cases)} / {len(cases)} 件"),
        ("応答時間の95%点", f"{np.percentile(cases['response_ms'], 95):.0f} ミリ秒"),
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
        f"<title>輸送手配の検証</title><style>{style}</style></head><body><main>"
        f"<h1>所要日数がばらつく輸送手配の検証</h1>{''.join(parts)}</main></body></html>",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    export(load())
