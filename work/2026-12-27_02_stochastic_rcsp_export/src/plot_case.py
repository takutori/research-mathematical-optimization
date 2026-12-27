"""問題文に載せる、輸送の流れと所要日数のばらつきの図を作る。"""

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

from .solver import ROOT, read_services

INK, GREEN, GOLD, PALE, BLUE = "#16334b", "#006c63", "#a34a16", "#e2f3f0", "#eaf0f8"


def workflow():
    """部品が集荷されてから海外の工場に着くまでの流れを描く。"""
    fig, ax = plt.subplots(figsize=(14, 5.6))
    ax.set(xlim=(0, 14), ylim=(0, 5.6))
    ax.axis("off")
    steps = [
        ("K  梱包拠点", "部品を集めて箱に詰め、\nコンテナに積む", "3拠点"),
        ("P  日本の港・空港", "輸出の手続きを済ませ、\n出発を待つ", "港3、空港1"),
        ("G  現地の港・空港", "荷を降ろし、\n輸入の手続きをする", "港2、空港1"),
        ("T  組立工場", "箱を開け、\n生産ラインに並べる", "1工場"),
    ]
    moves = ["トラック\n定期／専用", "船・航空\n週1便の船が多い", "鉄道・トラック"]
    for i, (title, work, count) in enumerate(steps):
        x = 1.75 + 3.5 * i
        ax.add_patch(
            FancyBboxPatch(
                (x - 1.2, 1.7),
                2.4,
                2.3,
                boxstyle="round,pad=0.04,rounding_size=0.09",
                fc=PALE if i in (1, 2) else BLUE,
                ec="none",
            )
        )
        ax.text(x, 3.6, title, ha="center", va="center", fontsize=13, color=GREEN)
        ax.text(x, 2.85, work, ha="center", va="center", fontsize=11.5, color=INK)
        ax.text(x, 2.05, count, ha="center", va="center", fontsize=11.5, color=GOLD)
        if i < 3:
            ax.annotate(
                "",
                (x + 2.25, 2.85),
                (x + 1.27, 2.85),
                arrowprops={"arrowstyle": "-|>", "lw": 2, "color": INK},
            )
            ax.text(
                x + 1.75,
                4.55,
                moves[i],
                ha="center",
                va="center",
                fontsize=11.5,
                color=INK,
            )
    ax.text(
        7,
        0.8,
        "梱包、手続き、輸送のどれも、その時々で所要日数が変わる",
        ha="center",
        fontsize=12.5,
        color=INK,
    )
    fig.savefig(ROOT / "img/workflow.png", dpi=145, bbox_inches="tight")
    plt.close(fig)


def durations():
    """西海岸の港へ向かう二つの船について、実績の所要日数を描く。"""
    services = [
        s for s in read_services() if s.from_state == "P3" and s.to_state == "G1_in"
    ]
    chosen = [s for s in services if s.operation in ("直行船", "積替え船")]
    fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    for ax, service in zip(axes, chosen, strict=True):
        days, shares = zip(*service.durations, strict=True)
        mean = sum(d * p for d, p in service.durations)
        bars = ax.bar(days, [p * 100 for p in shares], width=0.8, color="#257de0")
        ax.bar_label(bars, fmt="%.0f%%", color=INK)
        ax.set_title(
            f"{service.id}　{service.operation}　{service.cost_yen / 1e4:.0f}万円　"
            f"最短{days[0]}日、平均{mean:.1f}日",
            loc="left",
            color=INK,
        )
        ax.set_ylabel("実績の割合（%）")
        ax.set_ylim(0, max(shares) * 118)
        ax.spines[["top", "right"]].set_visible(False)
    axes[-1].set_xlabel("予定の出発日から現地の港に着くまでの日数")
    fig.tight_layout()
    fig.savefig(ROOT / "img/durations.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    fonts = ["Meiryo", "Yu Gothic", "Noto Sans CJK JP", "Hiragino Sans"]
    names = font_manager.get_font_names()
    plt.rcParams["font.family"] = next(f for f in fonts if f in names)
    workflow()
    durations()
