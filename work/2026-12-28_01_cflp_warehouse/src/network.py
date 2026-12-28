"""拠点（ノード）と運搬（エッジ）の図を、PNG と HTML の両方に描く。"""

from dataclasses import dataclass, field

import matplotlib.pyplot as plt
import plotly.graph_objects as go
from matplotlib.lines import Line2D

from . import charts, draw

# 拠点ごとの色。隣り合う拠点でも見分けられる順に使う。
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#8a4fc9", "#c79a00", "#d1447f", "#4c8a99", "#7a6652"]
OFF = "#b5bcc4"


@dataclass(frozen=True)
class Node:
    """点。shape は "square"（拠点）か "circle"（届け先）、size は半径の目安（pt）。"""

    x: float
    y: float
    label: str
    color: str = OFF
    shape: str = "circle"
    size: float = 9
    tip: str = ""
    hollow: bool = False
    shift: tuple = (0, 1)


@dataclass(frozen=True)
class Edge:
    """2点を結ぶ線。start と end は点の名前、width は太さ（pt）、
    bend は曲げ具合（線の長さに対する、膨らみの割合）。"""

    start: str
    end: str
    color: str = OFF
    width: float = 1.5
    dash: bool = False
    tip: str = ""
    bend: float = 0.0


@dataclass(frozen=True)
class View:
    """1枚の図。nodes は名前から Node への対応、legend は (説明, 色, 形) の並び。"""

    title: str
    nodes: dict
    edges: list
    legend: list = field(default_factory=list)


def points(view, edge):
    """線が通る点の、横と縦の並びを返す。

    Parameters
    ----------
    view : View
        線のある図。
    edge : Edge
        線。

    Returns
    -------
    tuple of list
        横と縦の位置。
    """
    a, b = view.nodes[edge.start], view.nodes[edge.end]
    steps = [m / 16 for m in range(17)]
    rise = [4 * edge.bend * s * (1 - s) for s in steps]
    return (
        [a.x + (b.x - a.x) * s - (b.y - a.y) * r for s, r in zip(steps, rise, strict=True)],
        [a.y + (b.y - a.y) * s + (b.x - a.x) * r for s, r in zip(steps, rise, strict=True)],
    )


def still(views, path, width=7.6, height=6.4):
    """図を横に並べて、PNG に保存する。

    Parameters
    ----------
    views : list of View
        並べる図。凡例は最初の図のものを使う。
    path : pathlib.Path
        保存先。
    width, height : float
        1枚の大きさ（インチ）。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, len(views), figsize=(width * len(views), height), squeeze=False)
    for ax, view in zip(axes[0], views, strict=True):
        ax.set_aspect("equal")
        ax.axis("off")
        ax.set_title(view.title, fontsize=15, color=draw.INK, loc="left")
        for e in view.edges:
            style = (0, (4, 2)) if e.dash else "-"
            ax.plot(
                *points(view, e),
                color=e.color,
                lw=e.width,
                ls=style,
                solid_capstyle="round",
                alpha=0.75,
                zorder=1,
            )
        for n in view.nodes.values():
            ax.plot(
                n.x,
                n.y,
                marker="s" if n.shape == "square" else "o",
                ms=n.size,
                mfc="#ffffff" if n.hollow else n.color,
                mec=n.color if n.hollow else "#ffffff",
                mew=1.6 if n.hollow else 1.2,
                zorder=3,
            )
            dx, dy = n.shift
            ax.annotate(
                n.label,
                (n.x, n.y),
                (dx * (n.size * 0.6 + 3), dy * (n.size * 0.6 + 3)),
                textcoords="offset points",
                ha={0: "center", 1: "left", -1: "right"}[dx],
                va={0: "center", 1: "bottom", -1: "top"}[dy],
                fontsize=11 if n.shape == "square" else 9.5,
                fontweight="bold" if n.shape == "square" else "normal",
                color=draw.INK,
                zorder=4,
                bbox={"fc": "#ffffff", "ec": "none", "alpha": 0.7, "pad": 0.6},
            )
        ax.margins(0.08)
    marks = []
    for text, color, shape in views[0].legend:
        if shape in ("line", "dash"):
            marks.append(Line2D([], [], color=color, lw=3, ls="--" if shape == "dash" else "-"))
        else:
            hollow = shape == "hollow"
            marks.append(
                Line2D(
                    [],
                    [],
                    ls="",
                    marker="o" if shape == "circle" else "s",
                    ms=10,
                    mfc="#ffffff" if hollow else color,
                    mec=color,
                )
            )
    texts = [text for text, _, _ in views[0].legend]
    fig.legend(marks, texts, loc="lower center", ncol=len(texts) or 1, frameon=False, fontsize=11)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    draw.save(fig, path)


def interactive(views, names, first, height=680):
    """図をボタンで切り替える、画面用の図を作る。

    Parameters
    ----------
    views : list of View
        切り替える図。
    names : list of str
        ボタンの文字。
    first : int
        最初に見せる図の番号。
    height : int
        高さ（px）。

    Returns
    -------
    plotly.graph_objects.Figure
        点や線にカーソルを合わせると、説明が出る図。
    """
    fig = charts.base(views[first].title, "", "", height)
    owners = []
    for n, view in enumerate(views):
        for e in view.edges:
            x, y = points(view, e)
            fig.add_scatter(
                x=x,
                y=y,
                mode="lines",
                line={
                    "color": e.color,
                    "width": e.width * 1.3,
                    "dash": "dash" if e.dash else "solid",
                },
                opacity=0.75,
                hovertemplate=f"{e.tip}<extra></extra>",
                visible=n == first,
                showlegend=False,
            )
            owners.append(n)
        dots = list(view.nodes.values())
        fig.add_trace(
            go.Scatter(
                x=[d.x for d in dots],
                y=[d.y for d in dots],
                mode="markers+text",
                marker={
                    "symbol": [d.shape for d in dots],
                    "size": [d.size * 1.4 for d in dots],
                    "color": ["#ffffff" if d.hollow else d.color for d in dots],
                    "opacity": 1,
                    "line": {
                        "color": [d.color if d.hollow else "#ffffff" for d in dots],
                        "width": 1.5,
                    },
                },
                text=[f"<b>{d.label}</b>" if d.shape == "square" else d.label for d in dots],
                textposition=[
                    {1: "top", 0: "middle", -1: "bottom"}[d.shift[1]]
                    + {0: " center", 1: " right", -1: " left"}[d.shift[0]]
                    for d in dots
                ],
                textfont={"size": 12, "color": charts.INK},
                customdata=[d.tip or d.label for d in dots],
                hovertemplate="%{customdata}<extra></extra>",
                visible=n == first,
                showlegend=False,
            )
        )
        owners.append(n)
    if len(views) > 1:
        buttons = [
            {
                "label": name,
                "method": "update",
                "args": [{"visible": [o == n for o in owners]}, {"title.text": view.title}],
            }
            for n, (name, view) in enumerate(zip(names, views, strict=True))
        ]
        menu = {
            "type": "buttons",
            "direction": "right",
            "x": 0,
            "y": 1.02,
            "xanchor": "left",
            "yanchor": "bottom",
            "active": first,
            "buttons": buttons,
        }
        fig.update_layout(updatemenus=[menu])
    fig.update_layout(margin={"l": 10, "r": 10, "t": 110, "b": 20}, hovermode="closest")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False, scaleanchor="x")
    return fig
