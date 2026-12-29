"""問題設定に載せる、続けて走る場面と小例の図を作る。答えは描かない。"""

from .draw import BLUE, GOLD, GREEN, INK, PALE, arrow, box, canvas, save
from .solver import ROOT


def next_trip(path):
    """1台のバスが、便を終えて次の便に間に合う様子を描く。"""
    fig, ax = canvas(12.5, 4.4)
    ax.text(0.2, 4.1, "1台のバスが、続けて2本の便を走る（貸切バス）", fontsize=14, color=INK)
    parts = (
        (1.9, 3.2, "通勤2\n中央駅→工業団地", BLUE, "7:30 〜 8:20"),
        (4.5, 1.6, "準備\n15分", PALE, ""),
        (6.7, 2.4, "空車で移動\n工業団地→空港\n27分", "#f7dfc0", ""),
        (8.75, 1.3, "待つ\n28分", "#eeeeee", ""),
        (11.0, 2.8, "空港発1\n空港→中央駅", BLUE, "9:30 〜 10:30"),
    )
    for x, width, text, color, clock in parts:
        box(ax, x, 2.6, width - 0.1, 1.1, text, color, 11.5)
        ax.text(x, 1.75, clock, ha="center", color=GOLD, fontsize=12)
    arrow(ax, (0.4, 1.35), (12.3, 1.35), INK)
    text = "便の終わり＋準備＋空車の移動が、次の便の始まりに間に合えば、同じバスで続けて走れる。"
    ax.text(0.2, 0.6, text, color=GREEN, fontsize=12)
    save(fig, path)


def small_case(path):
    """小例の4本の便を、時刻の順に描く。"""
    fig, ax = canvas(12, 5)
    title = "手で追える小例（貸切バス）　準備は10分"
    ax.text(0.2, 4.7, title, fontsize=14, color=INK)

    def spot(minute):
        return 1.2 + (minute - 480) / 30 * 1.15

    for hour in range(8, 13):
        x = spot(60 * hour)
        ax.plot([x, x], [0.95, 4.1], color="#e3e6ea", lw=1, zorder=0)
        ax.text(x, 4.2, f"{hour}:00", ha="center", color=INK, fontsize=11)
    trips = (("A", 480, 540, "駅→空港"), ("B", 540, 600, "駅→空港"))
    trips += (("C", 600, 660, "空港→駅"), ("D", 680, 740, "駅→空港"))
    for row, (name, begin, end, way) in enumerate(trips):
        y = 3.6 - 0.72 * row
        width = spot(end) - spot(begin)
        box(ax, (spot(begin) + spot(end)) / 2, y, width - 0.08, 0.45, f"{name}　{way}", BLUE, 11.5)
        text = f"{begin // 60}:{begin % 60:02d}〜{end // 60}:{end % 60:02d}"
        ax.text(spot(end) + 0.12, y, text, va="center", color=GOLD, fontsize=11)
    text = "空車の移動は、駅と空港の間が50分、車庫と駅の間が20分、車庫と空港の間が40分。"
    ax.text(0.2, 0.3, text, color=GREEN)
    save(fig, path)


if __name__ == "__main__":
    next_trip(ROOT / "img/next_trip.png")
    small_case(ROOT / "img/small_case.png")
