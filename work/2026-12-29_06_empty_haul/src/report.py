"""車ごとの1日の表と、地図・時刻の図を作る。"""

from collections import Counter

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patheffects import withStroke

from . import charts, draw
from .solver import BREAK, BREAK_EVERY, ROOT, audit, by_hand, flow, read_data, solve

HALO = [withStroke(linewidth=3.5, foreground="white")]
PLAN = ("最適な便の組み合わせ（基本条件）", "output/optimal_plan.png")
COLORS = {
    "荷物を運ぶ": "#2a78d6",
    "空で走る": "#eb6834",
    "積み降ろし": "#9fb3c8",
    "休憩": "#e3e6ea",
}


def timeline(data, loop):
    """輪を、最初の便の積み込みからたどり、1日の行動を並べる。

    Returns
    -------
    list of tuple
        (行動, 始まり, 終わり, 発地, 着地)。時刻は、始業からの分。積み降ろしの時間は、
        積み込みと荷降ろしに半分ずつ分ける。休憩は、運転の合計が4時間になるたびに取る。
    """
    rows, now, driven = [], 0.0, 0.0
    total = 60 * (loop.empty + loop.loaded) / data.speed

    def drive(kind, a, b):
        nonlocal now, driven
        left = 60 * data.km[a][b] / data.speed
        while left > 1e-9:
            step = min(left, BREAK_EVERY - driven % BREAK_EVERY)
            rows.append((kind, now, now + step, a, b))
            now, driven, left = now + step, driven + step, left - step
            if abs(driven % BREAK_EVERY) < 1e-9 and total - driven > 1e-9:
                rows.append(("休憩", now, now + BREAK, a, b))
                now += BREAK

    def handle(place):
        nonlocal now
        if data.handling:
            rows.append(("積み降ろし", now, now + data.handling / 2, place, place))
            now += data.handling / 2

    for k, after in zip(loop.order, [*loop.order[1:], loop.order[0]], strict=True):
        v = data.loads[k]
        handle(v.a)
        drive("荷物を運ぶ", v.a, v.b)
        handle(v.b)
        drive("空で走る", v.b, data.loads[after].a)
    return rows


def truck_rows(data, found):
    """1行が1種類の輪の表にする。"""
    rows = []
    for number, (loop, n) in enumerate(found.loops, 1):
        day = timeline(data, loop)
        text = []
        for k, after in zip(loop.order, [*loop.order[1:], loop.order[0]], strict=True):
            v = data.loads[k]
            gap = data.km[v.b][data.loads[after].a]
            text.append(f"{data.name(k)}（{v.shipper}）")
            if gap:
                text.append(f"空{gap}km")
        rows.append(
            {
                "loop": number,
                "trucks": n,
                "route": " → ".join(text),
                "loaded_km": loop.loaded,
                "empty_km": loop.empty,
                "drive_hours": round(
                    sum(b - a for k, a, b, *_ in day if "運ぶ" in k or "空" in k) / 60, 1
                ),
                "duty_hours": round(day[-1][2] / 60, 1),
            }
        )
    return pd.DataFrame(rows)


def empty_moves(data, found):
    """空で走る区間ごとの台数を数える。"""
    moves = Counter()
    for loop, n in found.loops:
        for k, after in zip(loop.order, [*loop.order[1:], loop.order[0]], strict=True):
            a, b = data.loads[k].b, data.loads[after].a
            if a != b:
                moves[a, b] += n
    return moves


def draw_map(ax, data, moves):
    """便（実線）と、空走行（破線）を、本数を付けて描く。"""
    spots = [(x, y) for _, x, y in data.places]
    carried = Counter()
    for v in data.loads:
        carried[v.a, v.b] += v.count

    def arrow(a, b, n, color, style):
        # 弧の向きをそろえると、行きと帰り、便と空走行が重ならない。
        bend = 0.12 if style == "-" else 0.26
        ax.annotate(
            "",
            spots[b],
            spots[a],
            arrowprops={
                "arrowstyle": "-|>",
                "color": color,
                "lw": 1.2 + 0.9 * n,
                "ls": style,
                "shrinkA": 11,
                "shrinkB": 11,
                "connectionstyle": f"arc3,rad={bend}",
            },
            zorder=2,
        )
        (x1, y1), (x2, y2) = spots[a], spots[b]
        # 数字は、矢印の曲線（2次のベジエ曲線）の、発地から t の割合の点に置く。
        t = 0.34 if style == "-" else 0.62
        side = 2 * t * (1 - t) * bend
        ax.text(
            x1 + t * (x2 - x1) + side * (y2 - y1),
            y1 + t * (y2 - y1) - side * (x2 - x1),
            str(n),
            ha="center",
            va="center",
            fontsize=10,
            color="white",
            bbox={"boxstyle": "circle,pad=0.2", "fc": color, "ec": "white", "lw": 1},
            zorder=4,
        )

    for (a, b), n in carried.items():
        arrow(a, b, n, COLORS["荷物を運ぶ"], "-")
    for (a, b), n in moves.items():
        arrow(a, b, n, COLORS["空で走る"], (0, (4, 2)))
    for name, x, y in data.places:
        ax.scatter([x], [y], s=130, color=draw.INK, zorder=5)
        ax.text(
            x,
            y + 6,
            name,
            ha="center",
            va="bottom",
            fontsize=13,
            fontweight="bold",
            color=draw.INK,
            path_effects=HALO,
            zorder=6,
        )
    ax.set_title("地図：数字は1日の台数", loc="left", fontsize=14)
    ax.set_aspect("equal")
    ax.set(xlim=(-5, 225), ylim=(-12, 148))
    ax.axis("off")


def draw_days(ax, data, found):
    """輪ごとの1日を、横棒で描く。"""
    short = {i: p[0] for i, p in enumerate(data.places)}
    for y, (loop, _) in enumerate(found.loops):
        for kind, begin, finish, a, b in timeline(data, loop):
            ax.barh(y, (finish - begin) / 60, 0.62, begin / 60, color=COLORS[kind], ec="white")
            # 棒に入る長さの文字だけを書く。1時間に、およそ4文字が入る。
            room = (finish - begin) / 60 * 4
            texts = (f"{short[a]}→{short[b]}", f"→{short[b]}")
            text = next((s for s in texts if len(s) <= room), None)
            if kind in ("荷物を運ぶ", "空で走る") and text:
                style = {"ha": "center", "va": "center", "fontsize": 9, "color": "white"}
                ax.text((begin + finish) / 120, y, text, **style)
        ax.text(
            data.duty_limit / 60 + 0.15,
            y,
            f"空{loop.empty}km",
            va="center",
            fontsize=10.5,
            color=draw.INK,
        )
    names = [f"輪{k}（{n}台）" for k, (_, n) in enumerate(found.loops, 1)]
    ax.set_yticks(range(len(names)), names, fontsize=11.5)
    ax.invert_yaxis()
    ax.axvline(data.duty_limit / 60, color="#b3401a", lw=1.6)
    ax.set_xlim(0, data.duty_limit / 60 + 1.4)
    ax.set_xticks(range(int(data.duty_limit // 60) + 1))
    ax.set_xlabel("始業からの時間", fontsize=12)
    ax.set_title("車の1日：赤い線は拘束時間の上限", loc="left", fontsize=14)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0)
    ax.grid(axis="x", color="#e6e9ed", lw=0.8)
    ax.set_axisbelow(True)


def plan_picture(data, found, path, title):
    """一つの計画を、左に地図、右に車の1日として、1枚に描く。

    Parameters
    ----------
    data : Data
        入力。
    found : Result
        求解の結果。
    path : pathlib.Path
        保存先。
    title : str
        問題の名前と、どの条件の解か。
    """
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(20, 8.6), gridspec_kw={"width_ratios": (1.1, 1)})
    draw_map(axes[0], data, empty_moves(data, found))
    draw_days(axes[1], data, found)
    loaded = sum(loop.loaded * n for loop, n in found.loops)
    rate = found.empty / (found.empty + loaded)
    text = f"{title}：{found.trucks}台、空走行{found.empty:,}km（走る距離の{100 * rate:.0f}%）"
    fig.suptitle(text, x=0.012, ha="left", fontsize=18, color=draw.INK)
    handles = [
        Line2D([], [], color=COLORS["荷物を運ぶ"], lw=4, label="荷物を運ぶ"),
        Line2D([], [], color=COLORS["空で走る"], lw=4, label="空で走る（地図では破線）"),
        Line2D([], [], color=COLORS["積み降ろし"], lw=8, label="積み降ろし"),
        Line2D([], [], color=COLORS["休憩"], lw=8, label="休憩"),
    ]
    fig.legend(handles=handles, ncols=4, frameon=False, loc="lower left", fontsize=13)
    fig.tight_layout(rect=(0, 0.05, 1, 0.97))
    draw.save(fig, path)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    found = solve(data)
    empty, trucks, _ = audit(data, found)
    hand_empty, hand_trucks = by_hand(data)
    lower, moves = flow(data)
    rows = truck_rows(data, found)
    rows.to_csv(ROOT / "output/loops.csv", index=False, encoding="utf-8-sig")
    names = [p[0] for p in data.places]
    table = pd.DataFrame(
        [
            {"from": names[a], "to": names[b], "trucks": n, "km": data.km[a][b]}
            for (a, b), n in moves.items()
        ]
    )
    table.to_csv(ROOT / "output/flow.csv", index=False, encoding="utf-8-sig")
    loaded = sum(v.count * data.km[v.a][v.b] for v in data.loads)
    both = pd.DataFrame(
        [
            {"plan": "今のやり方（荷主ごとに往復）", "empty_km": hand_empty, "trucks": hand_trucks},
            {"plan": "提案（1日で回れる輪）", "empty_km": empty, "trucks": trucks},
            {"plan": "下界（1日の上限を考えない流れ）", "empty_km": lower, "trucks": None},
        ]
    )
    both["loaded_km"] = loaded
    both["empty_rate"] = (both["empty_km"] / (both["empty_km"] + loaded)).round(3)
    both.to_csv(ROOT / "output/comparison.csv", index=False, encoding="utf-8-sig")
    plan_picture(data, found, ROOT / PLAN[1], "空輸送を減らす便の組み合わせの最適解（基本条件）")
    tiles = [
        ("空で走る距離", f"{hand_empty:,} → {empty:,} km"),
        ("車の台数", f"{hand_trucks} → {trucks} 台"),
        ("1日の上限を考えない下界", f"{lower:,} km"),
    ]
    charts.export(
        ROOT / "output/optimal_plan.html",
        "空輸送を減らす便の組み合わせ",
        tiles,
        {},
        {"車ごとの輪": rows, "比較": both, "下界の空走行": table},
        [(PLAN[0], ROOT / PLAN[1])],
    )


if __name__ == "__main__":
    main()
