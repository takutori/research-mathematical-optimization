"""問題文に載せる、渡り配線の説明図と業務の流れの図を作る。"""

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

from .solver import ROOT

INK, GREEN, GOLD, PALE, BLUE = "#16334b", "#006c63", "#a34a16", "#e2f3f0", "#eaf0f8"


def box(ax, x, y, width, height, text, color=BLUE, size=12):
    """角の丸い箱と、中央の文字を描く。

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        描画先。
    x, y : float
        箱の中心。
    width, height : float
        箱の大きさ。
    text : str
        箱の文字。
    color : str
        箱の色。
    size : float
        文字の大きさ。
    """
    ax.add_patch(
        FancyBboxPatch(
            (x - width / 2, y - height / 2),
            width,
            height,
            boxstyle="round,pad=0.03,rounding_size=0.09",
            fc=color,
            ec="none",
            zorder=2,
        )
    )
    ax.text(x, y, text, ha="center", va="center", fontsize=size, color=INK, zorder=3)


def daisy_chain():
    """制御盤から1台ずつ引く配線と、渡り配線を並べて描く。"""
    fig, axes = plt.subplots(2, 1, figsize=(12, 6.4))
    places = [4, 7, 10]
    amounts = [3, 2, 4]
    for ax, title in zip(
        axes,
        ["1台ずつ引く：出力口を3口使い、ケーブルが長い", "渡り配線：出力口は1口。手前ほど電流が大きい"],
        strict=True,
    ):
        ax.set(xlim=(0, 12), ylim=(0, 3))
        ax.axis("off")
        ax.set_title(title, fontsize=13.5, color=GREEN, loc="left")
        box(ax, 1, 1.9, 1.4, 1.0, "制御盤")
        for x, amount in zip(places, amounts, strict=True):
            box(ax, x, 1.9, 1.5, 1.0, f"機器\n{amount}A を使う", PALE, 11.5)
    for number, (x, amount) in enumerate(zip(places, amounts, strict=True)):
        y, start = 1.05 - 0.38 * number, 0.7 + 0.3 * number
        axes[0].plot([start, start, x, x], [1.38, y, y, 1.38], color=INK, lw=2)
        axes[0].text(x - 0.15, y + 0.06, f"{amount}A", ha="right", color=GOLD, fontsize=12)
    starts = [1.73, *(x + 0.78 for x in places[:-1])]
    for number, (start, x) in enumerate(zip(starts, places, strict=True)):
        flow = sum(amounts[number:])
        axes[1].plot([start, x - 0.78], [1.9, 1.9], color=INK, lw=1 + flow / 1.5)
        axes[1].text((start + x - 0.78) / 2, 2.1, f"{flow}A", ha="center", color=GOLD, fontsize=12)
    axes[1].text(
        6,
        0.7,
        "先の機器ほど、手前のケーブルの分も重なって電圧が下がる",
        ha="center",
        color=INK,
        fontsize=12.5,
    )
    fig.tight_layout()
    fig.savefig(ROOT / "img/daisy_chain.png", dpi=140)
    plt.close(fig)


def workflow():
    """レイアウト案から工事の手配までの流れを描く。"""
    fig, ax = plt.subplots(figsize=(14, 4.2))
    ax.set(xlim=(0, 14), ylim=(0, 4.2))
    ax.axis("off")
    steps = [
        "レイアウト案\n\n機器の位置、種類、\n電流を決める",
        "配線の計算\n\n上限を守る\n一番安い配線を出す",
        "打合せ\n\n費用と余裕を見て、\n案を直すか決める",
        "工事の手配\n\n担当者が確認して\n発注する",
    ]
    for i, text in enumerate(steps):
        x = 1.75 + 3.5 * i
        box(ax, x, 2.7, 2.4, 2.1, text, PALE if i == 1 else BLUE)
        if i < 3:
            ax.annotate(
                "",
                (x + 2.22, 2.7),
                (x + 1.27, 2.7),
                arrowprops={"arrowstyle": "-|>", "lw": 2, "color": INK},
            )
    ax.annotate(
        "",
        (1.75, 1.5),
        (8.75, 1.5),
        arrowprops={
            "arrowstyle": "-|>",
            "lw": 2,
            "color": GOLD,
            "connectionstyle": "bar,fraction=-0.08",
        },
    )
    ax.text(5.25, 0.45, "配線できない、高すぎるときは配置を直して、もう一度計算する", ha="center", color=GOLD, fontsize=12.5)
    fig.savefig(ROOT / "img/workflow.png", dpi=140, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    fonts = ["Meiryo", "Yu Gothic", "Noto Sans CJK JP", "Hiragino Sans"]
    names = font_manager.get_font_names()
    plt.rcParams["font.family"] = next(f for f in fonts if f in names)
    (ROOT / "img").mkdir(exist_ok=True)
    daisy_chain()
    workflow()
