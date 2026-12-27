"""現行ルールと提案を比べ、配線の明細と配置図を保存する。"""

import csv

from plotly.subplots import make_subplots

from .diagnose import diagnose
from .solver import ROOT, audit, measure, read_data, solve

BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#8a8a8a"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
KIND_STYLE = {
    "入出力ユニット": ("circle", BLUE),
    "カメラ": ("diamond", AQUA),
    "操作盤": ("square", GRAY),
    "電動シリンダ": ("triangle-up", ORANGE),
}


def current_rule(devices, settings):
    """制御盤に近い機器から順に、一番安くつなげる先へつなぐ。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。

    Returns
    -------
    dict of int to int
        機器の番号から、送る側の番号への対応。上限を守ってつなげる先がない
        機器は含めない。一度つないだ機器はつなぎ替えない。
    """
    near = sorted(
        range(1, len(devices) + 1),
        key=lambda j: (measure(devices, settings, 0, j)[0], j),
    )
    parent = {}
    for j in near:
        options = sorted(
            [0, *parent], key=lambda i: (measure(devices, settings, i, j)[1], i)
        )
        for i in options:
            trial = {**parent, j: i}
            if not audit(devices, settings, trial)["problems"]:
                parent = trial
                break
    return parent


def rows(devices, settings, plans):
    """案ごとの配線を、1本1行の明細にする。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。
    plans : dict of str to dict
        案の名前から配線への対応。

    Returns
    -------
    list of dict
        送り側、受け側、長さ（m）、費用（千円）、電流（A）、電圧降下（V）。
    """
    names = ["制御盤", *(d.id for d in devices)]
    result = []
    for plan, parent in plans.items():
        checked = audit(devices, settings, parent)
        for j in sorted(parent, key=lambda j: (checked["branch"][j], j)):
            length, cost = measure(devices, settings, parent[j], j)
            result.append(
                {
                    "plan": plan,
                    "branch": names[checked["branch"][j]],
                    "from": names[parent[j]],
                    "to": names[j],
                    "length_m": length,
                    "cost_kyen": cost,
                    "current_a": round(checked["current_a"][j], 1),
                    "drop_v": round(checked["drop_v"][j], 2),
                }
            )
    return result


def plot(devices, settings, plans):
    """配置図の上に、案ごとの配線を電流に応じた太さで描く。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。
    plans : dict of str to dict
        案の名前から配線への対応。

    Returns
    -------
    plotly.graph_objects.Figure
        案を上下に並べた図。
    """
    titles = []
    for name, parent in plans.items():
        checked = audit(devices, settings, parent)
        missing = len(checked["missing"])
        note = f"{missing}台は接続できず" if missing else "全台を接続"
        titles.append(f"{name}　{checked['cost_kyen']:,}千円、{note}")
    fig = make_subplots(rows=len(plans), cols=1, subplot_titles=titles, vertical_spacing=0.09)
    places = [(settings.cabinet_x_m, settings.cabinet_y_m)]
    places += [(d.x_m, d.y_m) for d in devices]
    for row, parent in enumerate(plans.values(), 1):
        checked = audit(devices, settings, parent)
        fig.add_hrect(
            y0=settings.aisle_y_m - 1,
            y1=settings.aisle_y_m + 1,
            fillcolor="#f1f1f1",
            line_width=0,
            layer="below",
            row=row,
            col=1,
        )
        for j, i in parent.items():
            (x0, y0), (x1, y1) = places[i], places[j]
            amount = checked["current_a"][j]
            fig.add_scatter(
                x=[x0, x1, x1],
                y=[y0, y0, y1],
                mode="lines",
                line={"color": INK, "width": 1 + amount / 4},
                opacity=0.55,
                hoverinfo="skip",
                showlegend=False,
                row=row,
                col=1,
            )
        for kind, (symbol, color) in KIND_STYLE.items():
            chosen = [j for j, d in enumerate(devices, 1) if d.kind == kind]
            fig.add_scatter(
                x=[places[j][0] for j in chosen],
                y=[places[j][1] for j in chosen],
                mode="markers+text",
                name=kind,
                legendgroup=kind,
                showlegend=row == 1,
                text=[devices[j - 1].id for j in chosen],
                textposition="top center",
                textfont={"size": 10, "color": INK},
                marker={
                    "symbol": [symbol if j in parent else "x" for j in chosen],
                    "color": color,
                    "size": 11,
                    "line": {"color": "#ffffff", "width": 2},
                },
                customdata=[
                    (
                        devices[j - 1].current_a,
                        checked["current_a"].get(j, 0),
                        checked["drop_v"].get(j, 0),
                    )
                    for j in chosen
                ],
                hovertemplate="%{text}<br>消費 %{customdata[0]:.1f}A<br>"
                "手前の電流 %{customdata[1]:.1f}A<br>"
                f"電圧降下 %{{customdata[2]:.2f}}V<extra>{kind}</extra>",
                row=row,
                col=1,
            )
        fig.add_scatter(
            x=[places[0][0]],
            y=[places[0][1]],
            mode="markers",
            name="制御盤",
            showlegend=row == 1,
            marker={"symbol": "star", "size": 18, "color": INK},
            hovertemplate="制御盤<extra></extra>",
            row=row,
            col=1,
        )
    fig.update_layout(
        height=430 * len(plans) + 140,
        font={"family": "system-ui, Meiryo, sans-serif", "color": MUTED, "size": 13},
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        margin={"l": 60, "r": 30, "t": 140, "b": 50},
        legend={"orientation": "h", "y": 1.06, "yanchor": "bottom", "x": 0},
    )
    fig.update_xaxes(title="ラインの方向（m）", gridcolor=GRID, zeroline=False)
    fig.update_yaxes(title="奥行（m）", gridcolor=GRID, zeroline=False, range=[-0.5, 21])
    return fig


def main(folder=ROOT):
    """入力を読み、最適な配線か、配線できない理由を出力する。

    Parameters
    ----------
    folder : Path
        入力のあるフォルダ。output/ に結果を保存する。

    Returns
    -------
    str
        担当者に見せる要約。
    """
    devices, settings = read_data(folder)
    target = folder / "output"
    target.mkdir(exist_ok=True)
    saved = [target / "plans.csv", target / "optimal_plan.html"]
    found = solve(devices, settings)
    if found.status == "実行不能":
        # 前回の案が残ると、今回の結果と取り違える。
        for path in saved:
            path.unlink(missing_ok=True)
        return diagnose(devices, settings).message()
    if not found.parent:
        for path in saved:
            path.unlink(missing_ok=True)
        return "未確定: 制限時間内に、配線の案も、配線できない証明も得られませんでした"
    plans = {"現行ルール": current_rule(devices, settings), "提案": found.parent}
    table = rows(devices, settings, plans)
    with saved[0].open("w", encoding="utf-8-sig", newline="") as sink:
        writer = csv.DictWriter(sink, table[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    plot(devices, settings, plans).write_html(saved[1])
    return f"{found.status}: {found.cost_kyen:,}千円（下界 {found.bound:,.1f}千円）"


if __name__ == "__main__":
    print(main())
