"""問題文に載せる、路線図と枠の使い方の図を作る。"""

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT, read_data

PLACE = {
    "札幌": (12, 6.4),
    "青森": (11, 5.1),
    "仙台": (11.3, 3.6),
    "東京": (10.2, 2.2),
    "新潟": (8.8, 4.3),
    "金沢": (6.8, 3.7),
    "名古屋": (7.8, 1.9),
    "大阪": (6, 1.6),
    "岡山": (4.3, 1.9),
    "高松": (4.6, 0.5),
    "広島": (2.7, 1.6),
    "福岡": (0.9, 1.1),
}


def network(data):
    """駅と区間、1方向の枠を描く。

    Parameters
    ----------
    data : Data
        入力。
    """
    fig, ax = canvas(13, 7.2)
    for (i, j), (_, slots) in data.rail.items():
        if (j, i) in data.rail and i > j:
            continue
        (x, y), (u, v) = PLACE[i], PLACE[j]
        ax.plot([x, u], [y, v], color=INK, lw=slots / 14, alpha=0.45, zorder=1)
        ax.text(
            (x + u) / 2,
            (y + v) / 2,
            slots,
            ha="center",
            va="center",
            fontsize=11,
            color=GOLD,
            bbox={"fc": "white", "ec": "none", "pad": 1.5},
            zorder=2,
        )
    plants = {v[0] for v in data.shipments.values()}
    for name, (x, y) in PLACE.items():
        box(ax, x, y, 1.05, 0.52, name, PALE if name in plants else BLUE)
    ax.text(0.3, 6.5, "緑の駅の近くに工場がある", fontsize=13, color=GREEN)
    ax.text(0.3, 5.95, "数字は、1方向・1週間に使える枠（12ftコンテナの半分を1とする）", fontsize=12, color=GOLD)
    save(fig, ROOT / "img/network.png")


def wagon():
    """貨車1両の枠を、2種類のコンテナがどう使うかを描く。"""
    fig, ax = canvas(13, 4.2)
    for y, sizes, note in (
        (3.1, [2] * 5, "12ftだけなら5個。10枠を使い切る"),
        (1.9, [5, 5], "31ftだけなら2個。10枠を使い切る"),
        (0.7, [5, 2, 2], "混ぜると、31ftが1個と12ftが2個。1枠が余る"),
    ):
        ax.plot([0.4, 7.4], [y - 0.42, y - 0.42], color=INK, lw=3)
        left = 0.4
        for size in sizes:
            width = 0.7 * size
            box(ax, left + width / 2, y, width - 0.14, 0.6, "31ft" if size == 5 else "12ft", PALE if size == 5 else BLUE)
            left += width
        ax.text(7.8, y, note, va="center", fontsize=12.5, color=INK)
    save(fig, ROOT / "img/wagon.png")


def workflow():
    """毎週の業務の流れを描く。"""
    fig, ax = canvas(13, 2.4)
    steps = ["木曜\n来週の荷物が決まる", "枠と不通の情報を\n確かめる", "鉄道とトラックに\n割り当てる", "担当者が確かめて\n手配する"]
    for n, text in enumerate(steps):
        x = 1.6 + 3.25 * n
        box(ax, x, 1.2, 2.5, 1.2, text, PALE if n == 2 else BLUE)
        if n < 3:
            arrow(ax, (x + 1.3, 1.2), (x + 1.92, 1.2))
    save(fig, ROOT / "img/workflow.png")


if __name__ == "__main__":
    network(read_data())
    wagon()
    workflow()
