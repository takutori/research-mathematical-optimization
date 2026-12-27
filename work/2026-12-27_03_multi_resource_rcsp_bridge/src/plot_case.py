"""問題文に載せる、点検から補修までの流れと残り年数の図を作る。"""

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

from .solver import ROOT

INK, GREEN, GOLD, PALE, BLUE = "#16334b", "#006c63", "#a34a16", "#e2f3f0", "#eaf0f8"


def workflow():
    """点検してから補修を発注するまでの一年の流れを描く。"""
    fig, ax = plt.subplots(figsize=(14, 4.6))
    ax.set(xlim=(0, 14), ylim=(0, 4.6))
    ax.axis("off")
    steps = [
        ("点検", "ひび割れやさびを調べ、\n残り年数を見積もる", "春〜夏"),
        ("条件の確認", "予算、職員、工費の\n見込みを集める", "秋"),
        ("計画の見直し", "10年分の補修の年度と\n工法を決める", "この演習"),
        ("発注・工事", "翌年度の分だけを\n発注する", "翌年度"),
    ]
    for i, (title, work, when) in enumerate(steps):
        x = 1.75 + 3.5 * i
        ax.add_patch(
            FancyBboxPatch(
                (x - 1.2, 1.4),
                2.4,
                2.3,
                boxstyle="round,pad=0.04,rounding_size=0.09",
                fc=PALE if i == 2 else BLUE,
                ec="none",
            )
        )
        ax.text(x, 3.3, title, ha="center", va="center", fontsize=13, color=GREEN)
        ax.text(x, 2.55, work, ha="center", va="center", fontsize=11.5, color=INK)
        ax.text(x, 1.75, when, ha="center", va="center", fontsize=11.5, color=GOLD)
        if i < 3:
            ax.annotate(
                "",
                (x + 2.25, 2.55),
                (x + 1.27, 2.55),
                arrowprops={"arrowstyle": "-|>", "lw": 2, "color": INK},
            )
    ax.text(
        7,
        0.6,
        "結果と条件は毎年変わるので、10年分の計画を毎年作り直す",
        ha="center",
        fontsize=12.5,
        color=INK,
    )
    fig.savefig(ROOT / "img/workflow.png", dpi=145, bbox_inches="tight")
    plt.close(fig)


def deterioration():
    """補修の時期による残り年数の変わり方を、一つの橋の例で描く。"""
    cases = [
        ("補修しない", {}, "#666666", "-"),
        ("3年度に予防補修（+8年）", {3: 8}, "#257de0", "-"),
        ("6年度に本格補修（+20年）", {6: 20}, "#f47230", "--"),
    ]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.axhspan(0, 5.5, color="#fdeee5", zorder=0)
    ax.text(0.85, 0.5, "残り5年以下：早期の措置が必要", color=GOLD, va="bottom")
    for name, repairs, color, style in cases:
        left, line = 8, []
        for year in range(1, 12):
            line.append(max(left, 0))
            left += repairs.get(year, 0) - 1
        ax.plot(range(1, 12), line, style, color=color, marker="o", lw=2, label=name)
    ax.set_xticks(range(1, 12))
    ax.set(xlim=(0.7, 11.3), ylim=(0, 25))
    ax.set_xlabel("年度の初め（11は計画の終わり）")
    ax.set_ylabel("残り年数")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(ROOT / "img/deterioration.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    fonts = ["Meiryo", "Yu Gothic", "Noto Sans CJK JP", "Hiragino Sans"]
    names = font_manager.get_font_names()
    plt.rcParams["font.family"] = next(f for f in fonts if f in names)
    (ROOT / "img").mkdir(exist_ok=True)
    workflow()
    deterioration()
