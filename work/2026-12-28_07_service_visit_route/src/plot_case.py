"""問題設定に載せる、1日の流れと小例の図を作る。答えは描かない。"""

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT


def one_visit(path):
    """1件の訪問が、移動・待ち・作業・次への移動の順に進むことを、時刻の帯で示す。"""
    fig, ax = canvas(12, 3.6)
    ax.text(0.2, 3.3, "1件の訪問と、約束の時間帯（保守点検の訪問計画）", fontsize=14, color=INK)

    def at(minute):
        return 0.6 + (minute - 600) / 160 * 11

    ax.barh(1.75, at(705) - at(645), 1.15, at(645), color="#dcebfb", zorder=0)
    ax.text(at(675), 2.5, "作業を始めてよい時間帯　10:45〜11:45", ha="center", color=INK)
    parts = (
        (610, 630, "移動\n20分", "#f6b999"),
        (630, 645, "待ち\n15分", "#e3e6ea"),
        (645, 695, "作業 50分", "#8fbdf0"),
        (695, 720, "次へ移動", "#f6b999"),
    )
    for begin, finish, text, color in parts:
        ax.barh(1.75, at(finish) - at(begin), 0.62, at(begin), color=color, ec="white", lw=2)
        ax.text(at((begin + finish) / 2), 1.75, text, ha="center", va="center", color=INK)
    for minute in range(600, 750, 15):
        ax.text(at(minute), 0.85, f"{minute // 60}:{minute % 60:02d}", ha="center", color=INK)
        ax.plot([at(minute)] * 2, [1.05, 1.15], color=INK, lw=1)
    ax.text(
        0.2,
        0.2,
        "早く着いたら待つ。始まりが時間帯に入っていればよく、終わりは過ぎてもよい。",
        color=GREEN,
    )
    save(fig, path)


def small_case(path):
    """小例の3件の位置、移動時間、約束の時刻を描く。"""
    fig, ax = canvas(10, 5)
    ax.text(0.2, 4.7, "手で追える小例（保守点検の訪問計画）", fontsize=14, color=INK)
    spots = {"営業所": (1.4, 2.4), "A": (5.0, 4.0), "B": (5.0, 0.9), "C": (8.4, 2.4)}
    legs = {
        ("営業所", "A"): (20, (3.0, 3.45)),
        ("営業所", "B"): (20, (3.0, 1.35)),
        ("営業所", "C"): (20, (3.4, 2.55)),
        ("A", "B"): (20, (5.3, 3.0)),
        ("A", "C"): (15, (6.9, 3.45)),
        ("B", "C"): (10, (6.9, 1.35)),
    }
    for (a, b), (minutes, spot) in legs.items():
        arrow(ax, spots[a], spots[b], "#aab4bf", width=1.4)
        arrow(ax, spots[b], spots[a], "#aab4bf", width=1.4)
        ax.text(*spot, f"{minutes}分", ha="center", color=GOLD, fontsize=12)
    texts = {
        "営業所": "営業所\n9:00に出て\n12:00までに戻る",
        "A": "A　3点\n作業60分　9:00〜10:00",
        "B": "B　3点\n作業60分　10:00〜10:30",
        "C": "C　4点\n作業40分　いつでも",
    }
    for name, (x, y) in spots.items():
        high = 1.05 if name == "営業所" else 0.75
        box(ax, x, y, 2.5, high, texts[name], PALE if name == "営業所" else BLUE, 11)
    save(fig, path)


if __name__ == "__main__":
    one_visit(ROOT / "img/one_visit.png")
    small_case(ROOT / "img/small_case.png")
