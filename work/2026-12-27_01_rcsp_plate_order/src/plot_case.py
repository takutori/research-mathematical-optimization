"""問題文の工程図と現行案の時間比較を再生成する。"""

import csv
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ["M2", "I1", "P2", "Q2", "H2"]
NAVY = "#16344c"
TEAL = "#00766d"


def plot_routes(rows):
    """小例の状態と手配の接続を図に保存する。

    Parameters
    ----------
    rows : list of dict
        見積の行。
    """
    labels = {
        "S": "手配開始", "A": "本社で切削済み", "B": "協力工場で切削済み",
        "C": "洗浄済み", "D": "めっき済み", "F": "出荷承認済み", "T": "引渡し済み",
    }
    points = {"S": (0, 0), "A": (2, 1), "B": (2, -1), "C": (4, 0),
                  "D": (6, 0), "F": (8, 0), "T": (10, 0)}
    groups = defaultdict(list)
    for row in rows:
        groups[row["from_state"], row["to_state"]].append(row["id"])

    fig, ax = plt.subplots(figsize=(14, 3.6))
    ax.set(xlim=(-0.8, 10.8), ylim=(-1.75, 1.75))
    ax.axis("off")
    for (start, end), ids in groups.items():
        x, y = points[start]
        u, v = points[end]
        ax.annotate("", (u, v), (x, y), arrowprops={
            "arrowstyle": "-|>", "color": NAVY, "lw": 2, "shrinkA": 20, "shrinkB": 21})
        offset = 0.23 if y == v else (0.4 if y+v > 0 else -0.4)
        ax.text((x+u)/2, (y+v)/2 + offset,
                " / ".join(ids), ha="center", va="center", color=TEAL, fontsize=13)
    for state, (x, y) in points.items():
        ax.text(x, y, state, color="white", fontsize=15, ha="center", va="center",
                bbox={"boxstyle": "circle,pad=0.45", "fc": NAVY, "ec": "none"})
        ax.text(x, y + (0.46 if state == "A" else -0.46), labels[state],
                ha="center", va="center", color=NAVY, fontsize=12)
    fig.savefig(ROOT / "output/routes.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_times(rows):
    """現行案の時間と担当者負荷を図に保存する。

    Parameters
    ----------
    rows : list of dict
        見積の行。
    """
    options = {row["id"]: row for row in rows}
    fig, axes = plt.subplots(2, 1, figsize=(11, 3.4), layout="constrained")
    colors = [NAVY, TEAL, "#395692", "#905022", "#694579"]
    for ax, (column, label, limit, unit) in zip(axes, [
        ("elapsed_h", "集荷までの経過時間", 64, "時間"),
        ("qa_min", "自社品質担当の拘束時間", 240, "分"),
    ]):
        total = 0
        ax.barh(0, limit, color="#e6edf1")
        for code, color in zip(CURRENT, colors):
            value = int(options[code][column])
            ax.barh(0, value, left=total, color=color)
            ax.text(total + value/2, 0, f"{code}\n{value}", ha="center",
                    va="center", fontsize=10, color="white")
            total += value
        ax.text((total+limit)/2, 0, f"残り {limit-total}", ha="center", va="center", color=NAVY)
        ax.set_title(f"{label}    {total} / {limit} {unit}", loc="left", color=NAVY)
        ax.set(xlim=(0, limit), ylim=(-0.6, 0.6))
        ax.axis("off")
    fig.savefig(ROOT / "output/current.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    available = set(font_manager.get_font_names())
    fonts = ["Meiryo", "Yu Gothic", "Noto Sans CJK JP", "Hiragino Sans"]
    plt.rcParams["font.family"] = next(name for name in fonts if name in available)
    with (ROOT / "options.csv").open(encoding="utf-8-sig") as source:
        options = list(csv.DictReader(source))
    plot_routes(options)
    plot_times(options)
