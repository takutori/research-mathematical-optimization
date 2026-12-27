"""検証結果の CSV から、計算時間・結果・実行不能のグラフを作る。"""

from html import escape

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .solver import ROOT

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
RAMP = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
REASONS = ["期限不足", "担当枠不足", "両方不足", "組合せ不可", "接続なし"]


def load():
    """保存済みの検証結果を読む。

    Returns
    -------
    dict of str to pandas.DataFrame
        検証名ごとの表。
    """
    names = ["scenarios", "grid", "sites", "site_counts", "scaling", "delay"]
    names.append("verification")
    return {name: pd.read_csv(ROOT / f"output/evaluation_{name}.csv") for name in names}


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
        margin={"l": 70, "r": 40, "t": 70, "b": 60},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
    )
    axis = {"gridcolor": GRID, "linecolor": "#c2c2c2", "zeroline": False}
    fig.update_xaxes(title=x_title, **axis)
    fig.update_yaxes(title=y_title, **axis)
    return fig


def plot_response(scenarios):
    """一回の依頼に答えるまでの時間の分布を描く。

    Parameters
    ----------
    scenarios : pandas.DataFrame
        条件ごとの結果。

    Returns
    -------
    plotly.graph_objects.Figure
        応答時間のヒストグラム。
    """
    values = scenarios["response_ms"]
    p95 = np.percentile(values, 95)
    fig = base_figure(
        f"依頼の95%は{p95:.0f}ミリ秒以内に回答できる",
        "1条件の応答時間（ミリ秒）",
        "条件数",
    )
    fig.add_histogram(
        x=values,
        xbins={"start": 0, "size": 10},
        marker={"color": BLUE, "line": {"color": "#ffffff", "width": 2}},
        hovertemplate="%{x}ミリ秒<br>%{y}件<extra></extra>",
    )
    fig.add_vline(
        x=p95,
        line_color=INK,
        line_width=1,
        annotation_text="95%点",
        annotation_font_color=INK,
    )
    return fig


def plot_scaling(scaling, kind):
    """規模と動的計画法の計算時間の関係を、両対数で描く。

    Parameters
    ----------
    scaling : pandas.DataFrame
        規模を変えた測定結果。
    kind : str
        「拠点数」または「時間の刻み」。

    Returns
    -------
    plotly.graph_objects.Figure
        中央値の線と、乱数の種による最小・最大の幅。
    """
    part = scaling[(scaling["kind"] == kind) & (scaling["method"] == "動的計画法")]
    stats = part.groupby("value")["seconds"].agg(["median", "min", "max"])
    longest = stats["median"].iloc[-1]
    title, axis = {
        "拠点数": (f"各工程16拠点でも{longest:.1f}秒で解ける", "各工程の拠点数"),
        "時間の刻み": (
            f"5分刻みにすると、4拠点でも{longest:.1f}秒かかる",
            "1時間の分割数（12は5分刻み）",
        ),
    }[kind]
    fig = base_figure(title, axis, "計算時間（秒、対数）")
    fig.add_scatter(
        x=stats.index,
        y=stats["median"],
        error_y={
            "type": "data",
            "symmetric": False,
            "array": stats["max"] - stats["median"],
            "arrayminus": stats["median"] - stats["min"],
            "thickness": 1,
        },
        mode="lines+markers",
        line={"color": BLUE, "width": 2},
        marker={"size": 9},
        hovertemplate=f"{axis} %{{x}}<br>中央値 %{{y:.3f}}秒<extra></extra>",
    )
    fig.update_xaxes(type="log", tickvals=stats.index, ticktext=stats.index.astype(str))
    fig.update_yaxes(type="log", tickvals=[0.01, 0.1, 1], ticktext=["0.01", "0.1", "1"])
    return fig


def plot_success(scenarios):
    """現行ルールと最適化で手配できた条件の数を比べる。

    Parameters
    ----------
    scenarios : pandas.DataFrame
        条件ごとの結果。

    Returns
    -------
    plotly.graph_objects.Figure
        手配できた件数の横棒。
    """
    counts = [scenarios["rule_ok"].sum(), scenarios["cost_yen"].notna().sum()]
    fig = base_figure(
        f"最適化で手配できる条件が{counts[1] - counts[0]}件増える",
        f"手配できた条件数（全{len(scenarios)}件）",
        "",
        260,
    )
    fig.add_bar(
        x=counts,
        y=["現行ルール", "最適化"],
        orientation="h",
        width=0.5,
        marker={"color": BLUE, "cornerradius": 4},
        text=[f"{c}件" for c in counts],
        textposition="outside",
        hovertemplate="%{y}　%{x}件<extra></extra>",
    )
    fig.update_xaxes(range=[0, len(scenarios)])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def plot_saving(scenarios):
    """両方で手配できた条件について、削減額の分布を描く。

    Parameters
    ----------
    scenarios : pandas.DataFrame
        条件ごとの結果。

    Returns
    -------
    plotly.graph_objects.Figure
        削減額のヒストグラム。
    """
    both = scenarios[scenarios["rule_ok"]]
    saving = (both["rule_cost_yen"] - both["cost_yen"]) / 10000
    fig = base_figure(
        f"両方で手配できる{len(both)}件では、中央値で{saving.median():.1f}万円安い",
        "現行ルールからの削減額（万円）",
        "条件数",
    )
    fig.add_histogram(
        x=saving,
        xbins={"start": 0, "size": 0.5},
        marker={"color": BLUE, "line": {"color": "#ffffff", "width": 2}},
        hovertemplate="%{x}万円<br>%{y}件<extra></extra>",
    )
    return fig


def plot_grid(grid):
    """期限と担当枠ごとの最小費用を色で示す。

    Parameters
    ----------
    grid : pandas.DataFrame
        格子状の感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        手配できない組を空白にした最小費用の図。
    """
    table = (
        grid.pivot(index="qa_limit", columns="deadline_h", values="cost_yen") / 10000
    )
    fig = base_figure(
        "期限と担当枠を締めるほど高くなり、左下では手配できない",
        "期限（時間）",
        "品質担当の上限（分）",
        460,
    )
    fig.add_heatmap(
        x=table.columns,
        y=table.index,
        z=table.values,
        colorscale=RAMP,
        xgap=2,
        ygap=2,
        hoverongaps=False,
        colorbar={"title": "最小費用<br>（万円）", "thickness": 14},
        hovertemplate="期限 %{x}時間<br>担当枠 %{y}分<br>%{z:.1f}万円<extra></extra>",
    )
    fig.add_scatter(
        x=[64],
        y=[240],
        mode="markers+text",
        marker={"size": 11, "color": "#ffffff", "line": {"color": INK, "width": 2}},
        text=["基本条件"],
        textposition="top center",
        textfont={"color": INK},
        hoverinfo="skip",
        showlegend=False,
    )
    fig.update_layout(plot_bgcolor="#efefef")
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    return fig


def plot_tradeoff(grid):
    """担当枠を固定し、期限を延ばしたときの最小費用を描く。

    Parameters
    ----------
    grid : pandas.DataFrame
        格子状の感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        担当枠ごとの費用の線。
    """
    fig = base_figure(
        "期限に余裕があるほど安く手配できる", "期限（時間）", "最小費用（万円）"
    )
    for limit, color, dash in [
        (150, ORANGE, "dash"),
        (180, AQUA, "dot"),
        (240, BLUE, "solid"),
    ]:
        rows = grid[(grid["qa_limit"] == limit) & grid["cost_yen"].notna()]
        fig.add_scatter(
            x=rows["deadline_h"],
            y=rows["cost_yen"] / 10000,
            mode="lines+markers",
            name=f"担当枠 {limit}分",
            line={"color": color, "width": 2, "dash": dash},
            marker={"size": 7},
            hovertemplate=f"担当枠{limit}分<br>期限 %{{x}}時間<br>%{{y:.1f}}万円<extra></extra>",
        )
    return fig


def plot_sites(sites):
    """拠点を一つだけ休止・混雑させたときの増額を描く。

    Parameters
    ----------
    sites : pandas.DataFrame
        拠点ごとの感度分析の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        費用が変わる拠点だけを並べた横棒。
    """
    table = sites.pivot(index="site", columns="change", values="extra_yen")
    names = sites.drop_duplicates("site").set_index("site")["task"]
    shown = table[(table > 0).any(axis=1)].sort_values("休止")
    fig = base_figure(
        f"{len(table)}拠点のうち、一つの変化で費用が上がるのは{len(shown)}拠点",
        "基本条件からの増額（円）",
        "",
        max(300, 130 + 55 * len(shown)),
    )
    for change, color in [("休止", BLUE), ("混雑", ORANGE)]:
        fig.add_bar(
            x=shown[change],
            y=[f"{names[site]} {site}" for site in shown.index],
            name=change,
            orientation="h",
            marker={"color": color, "cornerradius": 4},
            text=[f"{value:,.0f}" for value in shown[change]],
            textposition="outside",
            hovertemplate=f"%{{y}}　{change}<br>+%{{x:,.0f}}円<extra></extra>",
        )
    fig.update_layout(bargap=0.35, bargroupgap=0.08)
    fig.update_yaxes(showgrid=False)
    return fig


def plot_site_counts(counts):
    """同時に休止・混雑する拠点数と最小費用の関係を描く。

    Parameters
    ----------
    counts : pandas.DataFrame
        拠点数を増やした結果。

    Returns
    -------
    plotly.graph_objects.Figure
        中央値の線と、拠点の選び方による最小・最大の幅。
    """
    last = counts[counts["change"] == "休止"].iloc[-1]
    fig = base_figure(
        f"{last['count']}拠点が休止すると、手配できるのは{last['feasible_rate']:.0%}に下がる",
        "休止または混雑する拠点数（全24拠点）",
        "手配できた場合の最小費用（万円）",
    )
    for change, color, symbol, shift in [
        ("休止", BLUE, "circle", -0.08),
        ("混雑", ORANGE, "square", 0.08),
    ]:
        rows = counts[counts["change"] == change]
        fig.add_scatter(
            x=rows["count"] + shift,
            y=rows["median_yen"] / 10000,
            error_y={
                "type": "data",
                "symmetric": False,
                "array": (rows["max_yen"] - rows["median_yen"]) / 10000,
                "arrayminus": (rows["median_yen"] - rows["min_yen"]) / 10000,
                "thickness": 1,
            },
            mode="lines+markers",
            name=change,
            line={"color": color, "width": 2},
            marker={"size": 9, "symbol": symbol},
            customdata=rows[["count", "feasible_rate"]],
            hovertemplate=f"{change} %{{customdata[0]}}拠点<br>中央値 %{{y:.2f}}万円"
            "<br>手配できた割合 %{customdata[1]:.0%}<extra></extra>",
        )
    fig.update_xaxes(tickvals=sorted(counts["count"].unique()))
    return fig


def plot_delay(delay):
    """余裕を持たせる追加費用と納期遵守率の関係を描く。

    Parameters
    ----------
    delay : pandas.DataFrame
        遅れを加えた試行の結果。

    Returns
    -------
    plotly.graph_objects.Figure
        遅れの確率ごとの、費用と納期遵守率。
    """
    low = delay[delay["delay_rate"] == delay["delay_rate"].min()].sort_values(
        "cost_yen"
    )
    first = low.iloc[0]
    safe = low[low["on_time_rate"] >= 0.9].iloc[0]
    fig = base_figure(
        f"最安案の遵守率は{first['on_time_rate']:.0%}。"
        f"{safe['cost_yen'] - first['cost_yen']:,.0f}円の追加で{safe['on_time_rate']:.0%}になる（遅れ5%の場合）",
        "計画の費用（万円）",
        "納期遵守率（%）",
    )
    for rate, color, symbol in [(0.05, BLUE, "circle"), (0.15, ORANGE, "square")]:
        rows = delay[delay["delay_rate"] == rate].sort_values("cost_yen")
        fig.add_scatter(
            x=rows["cost_yen"] / 10000,
            y=rows["on_time_rate"] * 100,
            mode="lines+markers",
            name=f"各手配が{rate:.0%}の確率で2時間遅れる",
            line={"color": color, "width": 2},
            marker={"size": 9, "symbol": symbol},
            customdata=rows["planned_end_h"],
            hovertemplate="計画の引渡し %{customdata}時間<br>%{x:.1f}万円<br>遵守率 %{y:.1f}%<extra></extra>",
        )
    fig.update_yaxes(range=[0, 104])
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
    failed = scenarios[scenarios["status"] != "手配可能"]
    counts = failed["status"].value_counts().reindex(REASONS, fill_value=0)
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
    fig.update_xaxes(range=[0, max(counts.max(), 1) * 1.15])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def plot_relaxation(scenarios, column):
    """一つの上限だけを緩める場合に必要な量の分布を描く。

    Parameters
    ----------
    scenarios : pandas.DataFrame
        条件ごとの結果。
    column : str
        「extra_h」（期限の延長）または「extra_qa_min」（担当枠の追加）。

    Returns
    -------
    plotly.graph_objects.Figure
        必要な緩和量のヒストグラム。
    """
    failed = scenarios[scenarios["status"] != "手配可能"]
    extra = failed[column].dropna()
    name, unit, size = {
        "extra_h": ("期限の延長", "時間", 1),
        "extra_qa_min": ("担当枠の追加", "分", 5),
    }[column]
    fig = base_figure(
        f"{len(extra)}件は{name}だけで手配でき、最大でも{extra.max():.0f}{unit}で足りる",
        f"必要な{name}（{unit}）",
        "条件数",
        340,
    )
    fig.add_histogram(
        x=extra,
        xbins={"start": 0.5, "end": extra.max() + size, "size": size},
        marker={"color": BLUE, "line": {"color": "#ffffff", "width": 2}},
        hovertemplate=f"%{{x}}{unit}<br>%{{y}}件<extra></extra>",
    )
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
    cases, scaling = data["scenarios"], data["scaling"]
    return {
        "計算時間": [
            plot_response(cases),
            plot_scaling(scaling, "拠点数"),
            plot_scaling(scaling, "時間の刻み"),
        ],
        "結果の評価": [
            plot_success(cases),
            plot_saving(cases),
            plot_grid(data["grid"]),
            plot_tradeoff(data["grid"]),
            plot_sites(data["sites"]),
            plot_site_counts(data["site_counts"]),
            plot_delay(data["delay"]),
        ],
        "インフィージブルの評価": [
            plot_reasons(cases),
            plot_relaxation(cases, "extra_h"),
            plot_relaxation(cases, "extra_qa_min"),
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
    cases, checked = data["scenarios"], data["verification"]
    matched = (checked["match"] == "一致").sum()
    tiles = [
        ("応答時間の95%点", f"{np.percentile(cases['response_ms'], 95):.0f} ミリ秒"),
        ("手配できた条件", f"{cases['cost_yen'].notna().sum()} / {len(cases)} 件"),
        ("分枝限定法と費用が一致", f"{matched} / {len(checked)} 件"),
    ]
    body = "".join(
        f'<div class="tile"><span>{escape(k)}</span><strong>{escape(v)}</strong></div>'
        for k, v in tiles
    )
    parts = [f'<div class="tiles">{body}</div>']
    first = True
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
    labels = {
        "scenarios": "条件ごとの結果",
        "verification": "別解法との照合",
        "grid": "期限と担当枠の感度",
        "sites": "拠点の休止と混雑の感度",
        "site_counts": "同時に休止・混雑する拠点数",
        "scaling": "規模と計算時間",
        "delay": "遅れと納期遵守率",
    }
    for name, table in data.items():
        content = table.to_html(index=False, na_rep="—", border=0)
        parts.append(
            f'<details><summary>{labels[name]}</summary><div class="scroll">{content}</div></details>'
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
        f"<title>治具手配の検証</title><style>{style}</style></head><body><main>"
        f"<h1>治具手配の検証</h1>{''.join(parts)}</main></body></html>",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    export(load())
