"""問題設定の説明に使う図を img/ に作る。"""

import matplotlib.pyplot as plt

from . import draw
from .solver import HORIZON, ROOT, WEEK, read_data, scenarios

BLUE, GREY, RED = "#2a78d6", "#9aa5b1", "#b3401a"


def history():
    """2年分の、1週間の需要の合計を描く。"""
    demand, _ = read_data()
    weeks = [sum(demand[n : n + WEEK]) for n in range(0, len(demand), WEEK)]
    draw.canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(11, 3.4))
    ax.plot(range(1, len(weeks) + 1), weeks, color=BLUE, lw=1.8)
    ax.axvspan(78.5, 104.5, color="#eef6f2", zorder=0)
    ax.text(79, 20, "計画に使わず、確かめるための26週", fontsize=10.5, color=draw.INK)
    ax.set(
        xlim=(1, 104.5), ylim=(0, max(weeks) * 1.08), xlabel="週", ylabel="1週間の需要（ケース）"
    )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    draw.save(fig, ROOT / "img/history.png")


def futures():
    """過去の記録から切り出したシナリオを、重ねて描く。"""
    demand, s = read_data()
    picked = scenarios(demand, 78, s)
    draw.canvas(1, 1)
    plt.close()
    fig, ax = plt.subplots(figsize=(11, 3.8))
    for f in picked:
        ax.plot(range(HORIZON), f.demand, color=GREY, lw=0.8, alpha=0.55)
    ax.plot(range(HORIZON), picked[-1].demand, color=BLUE, lw=2.4, marker="o")
    text = "青は、その中の一つ"
    ax.text(HORIZON - 0.9, picked[-1].demand[-1], text, color=BLUE, fontsize=11, va="center")
    ax.set_xticks(range(HORIZON), [f"{d}" for d in "月火水木金土" * 2])
    ax.set(xlim=(-0.3, HORIZON + 1.2), ylabel="1日の需要（ケース）")
    ax.set_title(
        f"過去の2週間を{len(picked)}通り切り出し、「あり得る未来」とみなす", loc="left", fontsize=13
    )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    draw.save(fig, ROOT / "img/scenarios.png")


def small_case():
    """小例の、2つのシナリオの需要と、2つのルールの在庫を描く。"""
    draw.canvas(1, 1)
    plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    for ax, title, targets in (
        (axes[0], "いつも20個まで戻す", (20, 20)),
        (axes[1], "前日の需要の2倍に戻す", (10, 30)),
    ):
        for n, (name, demand) in enumerate((("少ない週", 10), ("多い週", 30))):
            color = (BLUE, RED)[n]
            ax.bar([n - 0.18], [targets[n]], 0.34, color=color, alpha=0.35)
            ax.bar([n + 0.18], [demand], 0.34, color=color)
            ax.text(n - 0.18, targets[n] + 0.8, f"補充 {targets[n]}", ha="center", fontsize=11)
            ax.text(n + 0.18, demand + 0.8, f"需要 {demand}", ha="center", fontsize=11)
            gap = targets[n] - demand
            text = "ぴったり" if not gap else f"{abs(gap)}個{'余る' if gap > 0 else '不足'}"
            ax.text(n, 36.5, f"{name}：{text}", ha="center", fontsize=12, color=draw.INK)
        ax.set_title(title, loc="left", fontsize=13, color=draw.INK)
        ax.set_xticks([])
        ax.set_ylim(0, 41)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("個")
    fig.tight_layout()
    draw.save(fig, ROOT / "img/small_case.png")


def main():
    """すべての説明図を作る。"""
    history()
    futures()
    small_case()


if __name__ == "__main__":
    main()
