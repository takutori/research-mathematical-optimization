"""問題設定に載せる、町の道路網と小例の図を作る。答えは描かない。"""

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from .draw import GOLD, INK, box, canvas, save
from .solver import ROOT, read_data

NEED, PLAIN = "#2a78d6", "#cfd5db"


def town(path):
    """原票から、町の道と、毎日点検する道を描く。数字は道の長さ（km）。"""
    data = read_data()
    canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(12.5, 9.5))
    for r in data.roads:
        (_, x1, y1), (_, x2, y2) = data.places[r.a], data.places[r.b]
        color = NEED if r.inspect else PLAIN
        ax.plot([x1, x2], [y1, y2], color=color, lw=6, solid_capstyle="round", zorder=1)
        text = f"{r.meters / 1000:.2f}"
        ax.text(
            (x1 + x2) / 2,
            (y1 + y2) / 2,
            text,
            ha="center",
            va="center",
            fontsize=10.5,
            color=INK,
            bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.9},
            zorder=2,
        )
    for i, (name, x, y) in enumerate(data.places):
        office = i == data.office
        color = INK if office else "#eaf0f8"
        ink = "white" if office else INK
        style = {"boxstyle": "round,pad=0.35", "fc": color, "ec": "none"}
        ax.text(
            x, y, name, ha="center", va="center", fontsize=11.5, color=ink, bbox=style, zorder=3
        )
    handles = [
        Line2D([], [], color=NEED, lw=6, label="毎日点検する道（11本）"),
        Line2D([], [], color=PLAIN, lw=6, label="月1回だけ点検する道（23本）"),
    ]
    ax.legend(
        handles=handles,
        ncols=2,
        frameon=False,
        loc="upper left",
        bbox_to_anchor=(0, 0),
        fontsize=12,
    )
    title = "町の道路網（道路点検の順路）。濃い箱が出発する市役所、数字は道の長さ（km）"
    ax.set_title(title, loc="left", fontsize=14.5, color=INK)
    ax.set_aspect("equal")
    ax.margins(0.07)
    ax.axis("off")
    save(fig, path)


def small_case(path):
    """小例の四角形の町と、道の長さを描く。"""
    fig, ax = canvas(8, 5.4)
    ax.text(0.1, 5.1, "手で追える小例（道路点検の順路）", fontsize=14, color=INK)
    spots = {"1": (1.5, 4.2), "2": (1.5, 1.0), "3": (6.2, 1.0), "4": (6.2, 4.2)}
    roads = (
        ("1", "2", "3km", (1.1, 2.6)),
        ("2", "3", "4km", (3.85, 0.65)),
        ("3", "4", "3km", (6.6, 2.6)),
        ("4", "1", "4km", (3.85, 4.5)),
        ("2", "4", "5km", (3.6, 2.85)),
    )
    for a, b, text, spot in roads:
        ax.plot(*zip(spots[a], spots[b], strict=True), color="#8a949e", lw=5, zorder=1)
        ax.text(*spot, text, ha="center", va="center", color=GOLD, fontsize=13)
    for name, (x, y) in spots.items():
        text = "1\n市役所" if name == "1" else name
        box(ax, x, y, 1.1, 0.7, text, "#e2f3f0" if name == "1" else "#eaf0f8", 12.5)
    save(fig, path)


if __name__ == "__main__":
    town(ROOT / "img/town.png")
    small_case(ROOT / "img/small_case.png")
