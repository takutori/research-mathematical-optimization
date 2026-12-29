"""荷台の配置図、3次元の置き方の図、置き場所の表を作る。"""

import matplotlib.pyplot as plt
import pandas as pd

from . import charts, draw
from .solver import (
    DEPTH,
    HEIGHT,
    ROOT,
    WIDTH,
    area_bound,
    by_hand,
    length_of,
    read_data,
    read_stack,
    solve,
    support,
)

PLAN = ("最適な置き方（基本条件）", "output/optimal_plan.png")
KINDS = {"そのまま置く": "#b9d6f7", "90度回して置く": "#f9c9ab", "回せない荷物": "#d5d9dd"}
TONES = ("#8fbdf0", "#f4a77d", "#84d3b2", "#e3c565", "#c3a6e4", "#b8bfc6")


def kind(data, place):
    """図の色分けのための、向きの種類。"""
    if not data.boxes[place.box].turn:
        return "回せない荷物"
    return "90度回して置く" if place.turned else "そのまま置く"


def place_rows(data, places):
    """1行が1つの荷物の、置き場所の表にする。

    Parameters
    ----------
    data : Data
        入力。
    places : iterable of Place
        置き場所。

    Returns
    -------
    pandas.DataFrame
        荷物、向き、左・前（・下）の角の座標、置いたときの大きさ（cm）。
    """
    names = ("left", "front", "bottom")[: len(data.bed)]
    sides = ("width", "depth", "height")[: len(data.bed)]
    rows = []
    for p in sorted(places, key=lambda p: (p.at[DEPTH], p.at[WIDTH], p.at[2:])):
        row = {"item": data.boxes[p.box].name, "way": kind(data, p)}
        row |= {f"{n}_cm": v for n, v in zip(names, p.at, strict=True)}
        row |= {f"{n}_cm": v for n, v in zip(sides, p.size, strict=True)}
        rows.append(row)
    return pd.DataFrame(rows)


def floor_picture(data, places, path, title):
    """荷台を上から見た配置図を描く。左が荷台の前（運転席の側）、右が後ろの扉。

    Parameters
    ----------
    data : Data
        2次元の入力。
    places : iterable of Place
        置き場所。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    width, depth = data.bed
    used = length_of(places)
    end = max(used, depth)
    draw.canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(15, 7.6))
    ax.add_patch(plt.Rectangle((0, 0), depth, width, fc="#f7f8f9", zorder=1))
    ax.add_patch(plt.Rectangle((0, 0), depth, width, fc="none", ec=draw.INK, lw=2.2, zorder=4))
    for p in places:
        (x, y), (w, h) = p.at, p.size
        out = y + h > depth
        color = KINDS[kind(data, p)]
        edge = "#b3401a" if out else "white"
        ax.add_patch(plt.Rectangle((y, x), h, w, fc=color, ec=edge, lw=2, zorder=2))
        text = f"{data.boxes[p.box].name}\n{w}×{h}"
        style = {"ha": "center", "va": "center", "color": draw.INK, "zorder": 3}
        ax.text(y + h / 2, x + w / 2, text, fontsize=12 if min(w, h) > 60 else 10.5, **style)
    ax.plot([used, used], [-3, width + 24], color=draw.GREEN, lw=2, ls="--", zorder=4)
    ax.text(used - 3, width + 16, f"使う奥行き {used}cm", ha="right", color=draw.GREEN, fontsize=13)
    ax.text(depth, -12, f"荷台の後ろ（{depth}cm）", ha="center", color="#b3401a", fontsize=12)
    ax.plot([depth, depth], [-7, width], color="#b3401a", lw=2.6, zorder=5)
    ax.text(0, -12, "荷台の前（運転席の側）", color=draw.INK, fontsize=12)
    ax.set(xlim=(-8, end + 12), ylim=(width + 24, -24), aspect="equal")
    ax.set_xlabel("前からの位置（cm）", fontsize=12)
    ax.set_ylabel("左からの位置（cm）", fontsize=12)
    ax.spines[:].set_visible(False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in KINDS.values()]
    fig.legend(handles, KINDS, ncols=3, frameon=False, loc="lower left", bbox_to_anchor=(0.03, 0))
    note = f"荷物の数字は、幅×奥行き（cm）。荷物の間は{data.gap}cm以上空ける。"
    fig.text(0.5, 0.018, note, fontsize=11.5, color=draw.INK)
    state = "荷台に載る" if used <= depth else f"荷台から{used - depth}cmはみ出す"
    fig.suptitle(f"{title}：{used}cm、{state}", x=0.012, ha="left", fontsize=16, color=draw.INK)
    fig.tight_layout(rect=(0, 0.04, 1, 0.99))
    draw.save(fig, path)


def stack_picture(data, places, path, title):
    """積み重ねた置き方を、斜めから見た図と、段ごとに上から見た図で示す。

    Parameters
    ----------
    data : Data
        3次元の入力。
    places : sequence of Place
        置き場所。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    used, share = length_of(places), support(places)
    draw.canvas(1, 1)
    plt.close()
    fig = plt.figure(figsize=(15, 7.4))
    ax = fig.add_subplot(1, 2, 1, projection="3d")
    ax.bar3d(
        *([p.at[k] for p in places] for k in (DEPTH, WIDTH, HEIGHT)),
        *([p.size[k] for p in places] for k in (DEPTH, WIDTH, HEIGHT)),
        color=[TONES[p.box % len(TONES)] for p in places],
        edgecolor="white",
        shade=True,
    )
    ax.set(xlim=(0, used), ylim=(0, data.bed[WIDTH]), zlim=(0, data.bed[HEIGHT]))
    ax.set_box_aspect((used, data.bed[WIDTH], data.bed[HEIGHT]))
    ax.set_xlabel("前から（cm）")
    ax.set_ylabel("左から（cm）")
    ax.set_zlabel("高さ（cm）")
    ax.set_title("斜めから見た図（色は右の図と同じ箱）", fontsize=12.5, color=draw.INK)
    ax.view_init(24, -58)
    floors = sorted({p.at[HEIGHT] > 0 for p in places})
    for row, upper in enumerate(floors):
        flat = fig.add_subplot(len(floors), 2, 2 + 2 * row)
        size = (used, data.bed[WIDTH])
        flat.add_patch(plt.Rectangle((0, 0), *size, fc="#f7f8f9", ec=draw.INK, lw=1.8))
        for p in places:
            corner, sides = (p.at[DEPTH], p.at[WIDTH]), (p.size[DEPTH], p.size[WIDTH])
            if (p.at[HEIGHT] > 0) == upper:
                color = TONES[p.box % len(TONES)]
                flat.add_patch(plt.Rectangle(corner, *sides, fc=color, ec="white", lw=2, zorder=2))
                text = f"{data.boxes[p.box].name}\n高さ {p.at[HEIGHT]}〜{p.at[HEIGHT] + p.size[HEIGHT]}"
                if upper:
                    text += f"\n支え {100 * share[p.box]:.0f}%"
                middle = (corner[0] + sides[0] / 2, corner[1] + sides[1] / 2)
                style = {"ha": "center", "va": "center", "color": draw.INK, "zorder": 4}
                flat.text(*middle, text, fontsize=9.5, **style)
            elif upper:
                dash = {"fc": "none", "ec": "#8a939b", "ls": "--", "lw": 1.3, "zorder": 3}
                flat.add_patch(plt.Rectangle(corner, *sides, **dash))
        flat.set(xlim=(-4, used + 4), ylim=(data.bed[WIDTH] + 4, -4), aspect="equal")
        head = "上の段（点線は、下にある箱）" if upper else "床に置く箱"
        flat.set_title(f"{head}を上から見た図", loc="left", fontsize=12.5, color=draw.INK)
        flat.spines[:].set_visible(False)
    head = f"{title}：奥行き{used}cm"
    fig.suptitle(head, x=0.012, ha="left", fontsize=16, color=draw.INK)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    draw.save(fig, path)


def main():
    """基本条件と3次元の例を解き、表と図を output/ に保存する。"""
    data, stack = read_data(), read_stack()
    found, now = solve(data), by_hand(data)
    high = solve(stack, settle=True)
    rows, stacked = place_rows(data, found.places), place_rows(stack, high.places)
    rows.to_csv(ROOT / "output/placement.csv", index=False, encoding="utf-8-sig")
    share = support(high.places)
    names = {stack.boxes[i].name: round(100 * v, 1) for i, v in share.items()}
    stacked["support_%"] = stacked["item"].map(names)
    stacked.to_csv(ROOT / "output/stack_placement.csv", index=False, encoding="utf-8-sig")
    name = "2次元パッキング（荷台への配置）"
    floor_picture(data, found.places, ROOT / PLAN[1], f"{name}の最適解・基本条件")
    old_path = ROOT / "output/current_plan.png"
    floor_picture(data, now, old_path, f"{name}の今のやり方・基本条件")
    stack_path = ROOT / "output/stack_plan.png"
    stack_picture(
        stack, high.places, stack_path, "3次元パッキング（箱の積み重ね）の最適解・小さな例"
    )
    bed = data.bed[DEPTH]
    tiles = [
        ("使う奥行き", f"{length_of(now)} → {found.length} cm"),
        ("荷台の奥行き", f"{bed} cm"),
        ("面積だけの下界", f"{area_bound(data)} cm"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "荷台への配置（2次元パッキング）の計画",
        tiles,
        {},
        {
            "置き場所": rows,
            "今のやり方の置き場所": place_rows(data, now),
            "3次元の例の置き場所": stacked,
        },
        [
            (PLAN[0], ROOT / PLAN[1]),
            ("今のやり方", old_path),
            ("3次元へ広げた小さな例", stack_path),
        ],
    )


if __name__ == "__main__":
    main()
