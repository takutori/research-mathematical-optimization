"""問題設定に載せる、1台の仕事の流れと小例の図を作る。答えは描かない。"""

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT


def one_truck(path):
    """1台が、車庫を出て、荷降ろしと待ちをはさみ、同じ車庫に戻るまでを、時刻の帯で示す。"""
    fig, ax = canvas(12, 3.9)
    ax.text(0.2, 3.6, "トラック1台の朝（食品卸の店舗配送）", fontsize=14, color=INK)

    def at(minute):
        return 0.4 + (minute - 300) / 165 * 11.2

    for begin, finish, name in ((330, 360, "A店の時間帯"), (390, 420, "B店の時間帯")):
        ax.barh(1.9, at(finish) - at(begin), 1.2, at(begin), color="#dcebfb", zorder=0)
        ax.text(at((begin + finish) / 2), 2.65, name, ha="center", color=INK)
    parts = (
        (310, 335, "移動\n25分", "#f6b999"),
        (335, 355, "荷降ろし\n20分", "#8fbdf0"),
        (355, 375, "移動\n20分", "#f6b999"),
        (375, 390, "待ち\n15分", "#e3e6ea"),
        (390, 415, "荷降ろし\n25分", "#8fbdf0"),
        (415, 445, "同じ車庫へ\n戻る 30分", "#f6b999"),
    )
    for begin, finish, text, color in parts:
        ax.barh(1.9, at(finish) - at(begin), 0.7, at(begin), color=color, ec="white", lw=2)
        ax.text(at((begin + finish) / 2), 1.9, text, ha="center", va="center", color=INK)
    for minute in range(300, 451, 15):
        ax.text(at(minute), 0.9, f"{minute // 60}:{minute % 60:02d}", ha="center", color=INK)
        ax.plot([at(minute)] * 2, [1.1, 1.2], color=INK, lw=1)
    text = "早く着いたら待つ。勤務時間は、車庫を出てから戻るまで（待ちも含む）。"
    ax.text(0.2, 0.2, text, color=GREEN)
    save(fig, path)


def small_case(path):
    """小例の車庫と店、移動時間、約束の時刻を描く。"""
    fig, ax = canvas(12, 6.4)
    title = "手で追える小例（食品卸の店舗配送）　積載量10台"
    ax.text(0.2, 6.1, title, fontsize=14, color=INK)
    spots = {
        "北": (1.6, 3.2),
        "A": (4.6, 4.9),
        "C": (4.6, 1.4),
        "D": (7.6, 4.9),
        "B": (7.6, 1.4),
        "南": (10.5, 3.2),
    }
    legs = {
        ("北", "A"): (20, (2.6, 4.25)),
        ("北", "C"): (20, (2.6, 2.05)),
        ("南", "B"): (20, (9.5, 2.05)),
        ("南", "D"): (20, (9.5, 4.25)),
        ("A", "C"): (10, (4.3, 3.1)),
        ("B", "D"): (10, (7.9, 3.1)),
        ("A", "D"): (25, (6.1, 5.0)),
        ("B", "C"): (25, (6.1, 1.5)),
    }
    for (a, b), (minutes, spot) in legs.items():
        arrow(ax, spots[a], spots[b], "#aab4bf", width=1.4)
        arrow(ax, spots[b], spots[a], "#aab4bf", width=1.4)
        ax.text(*spot, f"{minutes}分", ha="center", color=GOLD, fontsize=12)
    texts = {
        "北": "北の車庫\nトラック1台",
        "南": "南の車庫\nトラック1台",
        "A": "A　6台\n6:00〜6:20",
        "B": "B　5台\n6:30〜7:30",
        "C": "C　4台\n6:00〜6:20",
        "D": "D　3台\n6:30〜7:30",
    }
    for name, (x, y) in spots.items():
        box(ax, x, y, 1.9, 0.85, texts[name], PALE if name in "北南" else BLUE, 11)
    ax.text(0.2, 0.2, "荷降ろしは、どの店も30分。時刻は、荷降ろしを始めてよい時間帯。", color=GREEN)
    save(fig, path)


if __name__ == "__main__":
    one_truck(ROOT / "img/one_truck.png")
    small_case(ROOT / "img/small_case.png")
