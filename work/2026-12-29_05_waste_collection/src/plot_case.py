"""問題設定に載せる、町の道路網と小例の図を作る。答えは描かない。"""

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from .draw import GOLD, INK, box, canvas, save
from .solver import ROOT, read_data

NEED, PLAIN = "#2a78d6", "#cfd5db"


def town(path):
    """原票から、町の道とごみの量を描く。線の太さは量に比例させる。"""
    data = read_data()
    canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(13, 8))
    for r in data.roads:
        (_, x1, y1), (_, x2, y2) = data.places[r.a], data.places[r.b]
        width = 2 + r.kg / 80 if r.kg else 2
        ax.plot([x1, x2], [y1, y2], color=NEED if r.kg else PLAIN, lw=width, zorder=1)
        text = f"{r.kg}kg\n{r.meters / 1000:.2f}km" if r.kg else f"{r.meters / 1000:.2f}km"
        ax.text(
            (x1 + x2) / 2,
            (y1 + y2) / 2,
            text,
            ha="center",
            va="center",
            fontsize=10,
            color=INK,
            bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.9},
            zorder=2,
        )
    for i, (name, x, y) in enumerate(data.places):
        depot = i == data.depot
        color, ink = (INK, "white") if depot else ("#eaf0f8", INK)
        style = {"boxstyle": "round,pad=0.35", "fc": color, "ec": "none"}
        ax.text(x, y, name, ha="center", va="center", fontsize=12, color=ink, bbox=style, zorder=3)
    handles = [
        Line2D([], [], color=NEED, lw=7, label="ごみのある道（太いほど多い）"),
        Line2D([], [], color=PLAIN, lw=2, label="ごみのない道（通り抜けはできる）"),
    ]
    ax.legend(
        handles=handles,
        ncols=2,
        frameon=False,
        loc="upper left",
        bbox_to_anchor=(0, 0),
        fontsize=12,
    )
    title = "町の道と、ごみの量（ごみ収集の分担と順路）。濃い箱が、車の出る工場"
    ax.set_title(title, loc="left", fontsize=14.5, color=INK)
    ax.set_aspect("equal")
    ax.margins(0.07)
    ax.axis("off")
    save(fig, path)


def small_case(path):
    """小例の道と、長さ、ごみの量を描く。"""
    fig, ax = canvas(9, 5.6)
    ax.text(0.1, 5.3, "手で追える小例（ごみ収集の分担と順路）", fontsize=14, color=INK)
    spots = {"1": (1.0, 2.6), "2": (4.2, 4.3), "3": (4.2, 0.9), "4": (7.8, 2.6)}
    roads = (
        ("1", "2", "2km", False, (2.3, 3.8)),
        ("1", "3", "2km", False, (2.3, 1.4)),
        ("2", "3", "1km\n1t", True, (4.75, 2.6)),
        ("2", "4", "3km、4t", True, (6.5, 3.75)),
        ("3", "4", "3km、4t", True, (6.5, 1.45)),
    )
    for a, b, text, waste, spot in roads:
        color = NEED if waste else PLAIN
        ax.plot(*zip(spots[a], spots[b], strict=True), color=color, lw=7 if waste else 3, zorder=1)
        ax.text(*spot, text, ha="center", va="center", color=GOLD, fontsize=13)
    for name, (x, y) in spots.items():
        text = "1\n工場" if name == "1" else name
        box(ax, x, y, 1.0, 0.7, text, "#e2f3f0" if name == "1" else "#eaf0f8", 12.5)
    save(fig, path)


if __name__ == "__main__":
    town(ROOT / "img/town.png")
    small_case(ROOT / "img/small_case.png")
