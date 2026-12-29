"""問題設定に載せる、1台の積み方と小例の図を作る。答えは描かない。"""

from .draw import GOLD, GREEN, INK, canvas, save
from .solver import ROOT

SMALL = (
    ("飲料", 1800, 6),
    ("ふとん", 600, 18),
    ("ねじ", 1700, 7),
    ("食器", 900, 19),
    ("工具", 250, 2),
)


def bar(ax, x, y, width, share, text, color):
    """上限を枠、量を塗りつぶしにした帯を1本描く。"""
    ax.barh(y, width, 0.42, x, color="#eceff2")
    ax.barh(y, width * share, 0.42, x, color=color)
    ax.text(x + width + 0.12, y, text, va="center", color=INK, fontsize=11)


def one_truck(path):
    """重い荷物だけ、かさばる荷物だけを積むと、別々の上限で先に止まることを示す。"""
    fig, ax = canvas(12, 4.4)
    title = "4t車1台の積み方。種類ごとに、別々の上限がある（トラックの積み合わせ）"
    ax.text(0.2, 4.1, title, fontsize=14, color=INK)
    rows = (
        ("重い荷物だけ", (2700, 4.5, 3), "重さが先に満杯。\n荷台はがらがら"),
        ("かさばる荷物だけ", (400, 26.6, 9), "体積が先に満杯。\n重さには余裕がある"),
    )
    for k, (name, amounts, note) in enumerate(rows):
        y = 3.1 - 1.55 * k
        ax.text(0.2, y, name, va="center", color=INK, fontsize=12.5)
        limits = (("重さ", 2700, "kg"), ("体積", 26.6, "m³"), ("パレット", 10, "枚"))
        for j, ((kind, limit, unit), amount) in enumerate(zip(limits, amounts, strict=True)):
            full = amount == limit
            ax.text(3.6, y + 0.5 - 0.5 * j, kind, ha="right", va="center", color=INK, fontsize=11)
            text = f"{amount:,}{unit} / {limit:,}{unit}"
            color = "#d9622f" if full else "#8fbdf0"
            bar(ax, 3.75, y + 0.5 - 0.5 * j, 3.6, amount / limit, text, color)
        ax.text(10.0, y, note, va="center", color=GOLD, fontsize=11.5)
    note = "kg と m³ と枚は、足しても意味がない。3つとも上限以下なら載る。1つでも超えたら載らない。"
    ax.text(0.2, 0.15, note, color=GREEN)
    save(fig, path)


def small_case(path):
    """小例の5つの荷物の、重さと体積を並べて示す。"""
    fig, ax = canvas(12, 4.0)
    title = "手で追える小例：4t車は1台につき、重さ2,700kgまで、体積26m³まで"
    ax.text(0.2, 3.7, title, fontsize=14, color=INK)
    ax.text(3.6, 3.2, "重さ", ha="center", color=INK, fontsize=12)
    ax.text(8.6, 3.2, "体積", ha="center", color=INK, fontsize=12)
    for k, (name, weight, volume) in enumerate(SMALL):
        y = 2.8 - 0.56 * k
        ax.text(1.5, y, name, ha="right", va="center", color=INK, fontsize=12.5)
        bar(ax, 1.7, y, 3.8, weight / 2700, f"{weight:,}kg", "#2a78d6")
        bar(ax, 6.7, y, 3.8, volume / 26, f"{volume}m³", "#eb6834")
    ax.text(0.2, 0.05, "帯の右端が、1台の上限。何台あれば足りるか。", color=GREEN)
    save(fig, path)


if __name__ == "__main__":
    one_truck(ROOT / "img/one_truck.png")
    small_case(ROOT / "img/small_case.png")
