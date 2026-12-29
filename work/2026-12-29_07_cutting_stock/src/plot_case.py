"""問題設定に載せる、1本の切り方と小例の図を作る。答えは描かない。"""

from .draw import GOLD, GREEN, INK, canvas, save
from .solver import ROOT


def one_bar(path):
    """定尺1本から3本を切り出し、切りしろと余りが出る様子を示す。"""
    fig, ax = canvas(12, 3.4)
    title = "定尺1本の切り方の例（鉄筋の切り出し）"
    ax.text(0.2, 3.1, title, fontsize=14, color=INK)
    at, scale = 0.5, 11 / 10000
    for length, color in ((2980, "#8fbdf0"), (2980, "#8fbdf0"), (1940, "#f6c9ae")):
        ax.barh(1.7, length * scale, 0.7, at, color=color)
        ax.text(at + length * scale / 2, 1.7, f"{length:,}mm", ha="center", va="center", color=INK)
        at += length * scale
        ax.barh(1.7, 0.05, 0.9, at, color=GOLD, zorder=3)
        at += 0.05
    ax.barh(1.7, 11.5 - at, 0.7, at, color="#d5dae0", hatch="///", ec="white", lw=0)
    ax.annotate(
        "切りしろ 5mm（図では太く描いた）",
        (0.5 + 2980 * scale + 0.03, 1.25),
        (4.3, 0.75),
        color=GOLD,
        arrowprops={"arrowstyle": "-", "color": GOLD},
    )
    ax.text((at + 11.5) / 2, 1.7, "余り", ha="center", va="center", color=INK, zorder=4)
    ax.annotate("", (11.5, 2.65), (0.5, 2.65), arrowprops={"arrowstyle": "<->", "color": INK})
    ax.text(6, 2.75, "定尺 10,000mm", ha="center", color=INK)
    text = "切るたびに、刃の幅だけ鉄筋が削れて粉になる。余りは、短すぎると使い道がない。"
    ax.text(0.2, 0.2, text, color=GREEN)
    save(fig, path)


def small_case(path):
    """小例の注文と、切り方の候補を3つ示す。"""
    fig, ax = canvas(12, 4.2)
    title = "手で追える小例：10mの定尺から、4mを20本、3mを40本（鉄筋の切り出し）"
    ax.text(0.2, 3.9, title, fontsize=14, color=INK)
    rows = (("切り方ア", (4, 4)), ("切り方イ", (3, 3, 3)), ("切り方ウ", (4, 3, 3)))
    for k, (name, parts) in enumerate(rows):
        y, at = 3.0 - k * 0.95, 2.0
        ax.text(1.7, y, name, ha="right", va="center", color=INK, fontsize=12)
        ax.barh(y, 9, 0.6, 2.0, color="#e3e6ea", hatch="///", ec="#b9c0c8", lw=0)
        for part in parts:
            color = "#8fbdf0" if part == 4 else "#f6c9ae"
            ax.barh(y, part * 0.9, 0.6, at, color=color, ec="white", lw=2, zorder=2)
            style = {"ha": "center", "va": "center", "color": INK}
            ax.text(at + part * 0.45, y, f"{part}m", zorder=3, **style)
            at += part * 0.9
        ax.text(11.15, y, f"余り{10 - sum(parts)}m", va="center", color=INK)
    ax.text(0.2, 0.25, "それぞれの切り方を、何回使えばよいか。", color=GREEN)
    save(fig, path)


if __name__ == "__main__":
    one_bar(ROOT / "img/one_bar.png")
    small_case(ROOT / "img/small_case.png")
