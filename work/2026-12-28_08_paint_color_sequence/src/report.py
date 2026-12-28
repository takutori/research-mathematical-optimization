"""塗る順の明細と、明るさ・洗浄時間・時刻の図を作る。"""

import colorsys
from itertools import pairwise

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import ROOT, audit, by_rule, read_data, solve

PLAN = ("最適な塗る順（基本条件）", "output/optimal_plan.png")
HUES = {"赤": 0.03, "黄": 0.13, "緑": 0.36, "青": 0.59}
WASH = "#8a949e"
HALO = [withStroke(linewidth=4, foreground="white")]


def paint(color):
    """色味と明るさから、図に使う色を決める。"""
    light = 0.12 + 0.82 * color.lightness / 100
    if color.hue == "無彩":
        return (light, light, light)
    return colorsys.hls_to_rgb(HUES[color.hue], light, 0.65)


def plan_rows(data, order):
    """1行が一つの色の明細にする。

    Parameters
    ----------
    data : Data
        入力。
    order : sequence of int
        塗る順。

    Returns
    -------
    pandas.DataFrame
        順番、色、直前の洗浄、塗り始めと塗り終わり（始業からの分）。最後の行は終業時の洗浄。
    """
    rows, now = [], 0
    for k, (_, j, wash) in enumerate(audit(data, order)[1], 1):
        color = data.colors[j - 1] if j else None
        begin = now + wash
        now = begin + (color.minutes if color else 0)
        rows.append(
            {
                "no": k if color else "",
                "color": color.name if color else "終業時の洗浄",
                "lightness": color.lightness if color else "",
                "metallic": int(color.metallic) if color else "",
                "wash_before": wash,
                "begin": begin if color else "",
                "finish": now,
            }
        )
    return pd.DataFrame(rows)


def ladder(ax, data, order):
    """横に塗る順、縦に明るさをとり、切り替えごとの洗浄の時間を書く。"""
    colors = [data.last, *(data.colors[k - 1] for k in order)]
    steps = audit(data, order)[1]
    for k, (a, b) in enumerate(pairwise(colors)):
        up = b.lightness > a.lightness
        ink = "#b3401a" if up else "#7b8794"
        style = {"arrowstyle": "-|>", "color": ink, "lw": 2.4 if up else 1.6}
        ax.annotate(
            "",
            (k + 1, b.lightness),
            (k, a.lightness),
            arrowprops=style | {"shrinkA": 15, "shrinkB": 15},
        )
        middle = (a.lightness + b.lightness) / 2
        text = {"ha": "center", "fontsize": 12, "color": ink, "fontweight": "bold"}
        ax.text(k + 0.5, middle + 9, steps[k][2], **text)
    for k, v in enumerate(colors):
        mark = {"marker": "D" if v.metallic else "o", "s": 420, "color": [paint(v)]}
        ax.scatter([k], [v.lightness], ec="#33424f", lw=1.2, zorder=3, **mark)
        name = f"前日の\n{v.name}" if k == 0 else v.name
        text = {"ha": "center", "va": "top", "fontsize": 11.5, "color": draw.INK}
        ax.text(k + 0.1, v.lightness - 11, name, path_effects=HALO, zorder=4, **text)
    ax.set(xlim=(-0.7, len(colors) - 0.3), ylim=(-18, 116))
    ax.set_ylabel("明るさ", fontsize=12)
    ax.set_xticks([])
    ax.spines[["top", "right", "bottom"]].set_visible(False)


def band(ax, data, order, start=480):
    """始業からの時刻の帯に、塗る時間と洗浄の時間を並べる。"""
    now = start
    for _, j, wash in audit(data, order)[1]:
        ax.barh(0, wash, 0.8, now, color=WASH, ec="white", lw=1)
        now += wash
        if j:
            v = data.colors[j - 1]
            ax.barh(0, v.minutes, 0.8, now, color=[paint(v)], ec="#33424f", lw=1)
            now += v.minutes
    ticks = range(start, now + 60, 60)
    ax.set_xticks(ticks, [f"{t // 60}:00" for t in ticks], fontsize=11)
    ax.set(xlim=(start - 12, now + 12), ylim=(-0.5, 0.5), yticks=[])
    ax.set_title(
        f"1日の流れ（灰色が洗浄）。{now // 60}:{now % 60:02d}に終わる", loc="left", fontsize=13
    )
    ax.spines[["top", "right", "left"]].set_visible(False)


def plan_picture(data, plans, path, title):
    """塗る順を、上に明るさの上り下り、下に時刻の帯として描く。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        案の名前から塗る順への対応。1案なら1枚に大きく、2案なら縦に並べる。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    ratios = [4.2, 1] * len(plans)
    shape = {"gridspec_kw": {"height_ratios": ratios}, "figsize": (18, 8 * len(plans))}
    _, axes = plt.subplots(2 * len(plans), 1, **shape)
    for k, (name, order) in enumerate(plans.items()):
        ladder(axes[2 * k], data, order)
        axes[2 * k].set_title(
            f"{name}：洗浄 合計{audit(data, order)[0]}分", loc="left", fontsize=15, color=draw.INK
        )
        band(axes[2 * k + 1], data, order)
    fig = axes[0].figure
    fig.suptitle(title, x=0.01, ha="left", fontsize=18, color=draw.INK)
    note = (
        "矢印の数字は洗浄の時間（分）。赤い矢印は、明るい色へ戻る切り替え。"
        "ひし形はメタリック。最後の灰色は終業時の洗浄。"
    )
    fig.text(0.01, 0.008, note, fontsize=12.5, color=draw.INK)
    fig.tight_layout(rect=(0, 0.03, 1, 0.99))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    now, best = by_rule(data), solve(data).order
    rows, old = plan_rows(data, best), plan_rows(data, now)
    rows.to_csv(ROOT / "output/schedule.csv", index=False, encoding="utf-8-sig")
    title = "塗装ラインの色の順番（18色、前日の最後は紺）"
    plan_picture(data, {"最適な塗る順": best}, ROOT / PLAN[1], title)
    both = {"今のやり方": now, "提案": best}
    path = ROOT / "output/plan_comparison.png"
    plan_picture(data, both, path, "塗装ラインの色の順番：今のやり方と提案")
    before, after = audit(data, now)[0], audit(data, best)[0]
    tiles = [
        ("洗浄の時間の合計", f"{before} → {after} 分"),
        ("今のやり方より", f"{1 - after / before:.1%} 減"),
        ("塗る色", f"{len(best)} 色"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "塗装ラインの色の順番",
        tiles,
        {},
        {"提案の順番": rows, "今のやり方の順番": old},
        [(PLAN[0], ROOT / PLAN[1]), ("今のやり方との比較", path)],
    )


if __name__ == "__main__":
    main()
