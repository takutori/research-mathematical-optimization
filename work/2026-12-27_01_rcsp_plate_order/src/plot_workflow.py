"""製品の模式図、手配の流れ、接続例を作る。"""
import csv

import matplotlib.pyplot as plt
from build_quotes import ROOT, STEPS
from matplotlib import font_manager
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

INK = "#16334b"
GREEN = "#006c63"
GOLD = "#a34a16"
PALE = "#e2f3f0"
BLUE = "#eaf0f8"


def canvas(height):
    """模式図の描画領域を作る。

    Parameters
    ----------
    height : float
        高さ。

    Returns
    -------
    tuple
        Figure と Axes。
    """
    fig, ax = plt.subplots(figsize=(14, height))
    ax.set(xlim=(0, 14), ylim=(0, height), aspect="equal")
    ax.axis("off")
    return fig, ax


def label(ax, x, y, text, color=INK, size=13):
    """中央揃えの説明文を置く。

    Parameters
    ----------
    ax : Axes
        描画先。
    x : float
        中心の横座標。
    y : float
        中心の縦座標。
    text : str
        表示内容。
    color : str
        文字色。
    size : int
        文字サイズ（ポイント）。
    """
    ax.text(x, y, text, ha="center", va="center", fontsize=size, color=color, linespacing=1.55)


def arrow(ax, start, end):
    """工程間の矢印を描く。

    Parameters
    ----------
    ax : Axes
        描画先。
    start : tuple
        始点座標。
    end : tuple
        終点座標。
    """
    ax.annotate("", end, start, arrowprops={"arrowstyle": "-|>", "lw": 2, "color": INK})


def card(ax, x, y, width, height, text, fill=BLUE, size=13):
    """作業を示す角丸の枠と文字を描く。

    Parameters
    ----------
    ax : Axes
        描画先。
    x : float
        中心の横座標。
    y : float
        中心の縦座標。
    width : float
        幅。
    height : float
        高さ。
    text : str
        表示内容。
    fill : str
        背景色。
    size : int
        文字サイズ（ポイント）。
    """
    ax.add_patch(FancyBboxPatch((x-width/2, y-height/2), width, height,
                                boxstyle="round,pad=0.04,rounding_size=0.09",
                                fc=fill, ec="none"))
    label(ax, x, y, text, size=size)


def save(fig, name):
    """図を PNG として保存して閉じる。

    Parameters
    ----------
    fig : Figure
        保存対象。
    name : str
        出力ファイル名。
    """
    fig.savefig(ROOT / "output" / name, dpi=145, bbox_inches="tight")
    plt.close(fig)


def fixture():
    """治具の使用手順を図に保存する。"""
    fig, ax = canvas(4.4)
    for x, title in [(2.3, "① 今回納める板"), (7, "② 客先でピンを取り付ける"), (11.7, "③ 部品の穴をピンに合わせる")]:
        label(ax, x, 4, title, size=14)
        ax.add_patch(Rectangle((x-1.9, 1), 3.8, 2.4, fc="#c2d2e0", ec=INK, lw=1.5))
        if x > 10:
            ax.add_patch(Rectangle((x-1.55, 1.45), 3.1, 1.5, fc="#a9e5d9", ec=GREEN, lw=2))
        for dx in (-1, 1):
            ax.add_patch(Circle((x+dx, 2.2), 0.23, fc="white", ec=INK))
            if x > 5:
                ax.add_patch(Circle((x+dx, 2.2), 0.17, fc=GOLD))
    label(ax, 2.3, 0.5, "白い穴にピンが入る", size=12)
    label(ax, 7, 0.5, "茶色の丸が位置決めピン", GOLD, 12)
    label(ax, 11.7, 0.5, "緑の部品を同じ位置に置ける", GREEN, 12)
    save(fig, "fixture.png")


def workflow():
    """六つの製造工程を図に保存する。"""
    fig, ax = canvas(6)
    for i, (code, task, *_) in enumerate(STEPS):
        x = [2.2, 7, 11.8, 11.8, 7, 2.2][i]
        y = 4.55 if i < 3 else 1.45
        card(ax, x, y, 3.9, 2.15, "", PALE if i in (1, 4) else BLUE)
        label(ax, x, y+0.62, f"{i+1}   {code}   {task}", GREEN, 13)
        label(ax, x, y, ["鋼板を削り、穴を開ける", "穴の位置と径を測る", "油を落とし、対象外を覆う",
                         "防錆用の膜をつける", "膜厚と完成寸法を確認", "保護材で包み、書類を添付"][i], size=12)
        label(ax, x, y-0.64, ["加工済みの板", "測定記録付きの板", "処理の準備が済んだ板",
                              "表面処理済みの板", "出荷許可の出た板", "集荷待ちの荷物"][i], GOLD, 12)
    for x in (4.6, 9.4):
        arrow(ax, (x-0.39, 4.55), (x+0.39, 4.55))
        arrow(ax, (x+0.39, 1.45), (x-0.39, 1.45))
    arrow(ax, (11.8, 3.44), (11.8, 2.56))
    save(fig, "workflow.png")


def choices(rows):
    """切削までの輸送と加工の選択肢を図に保存する。

    Parameters
    ----------
    rows : list of dict
        見積の行。
    """
    fig, ax = canvas(5.4)
    card(ax, 1.7, 2.7, 3, 1.4, "S   材料倉庫\n月曜 09:00")
    card(ax, 7, 2.7, 3, 1.4, "M1_in\n切削工場１に到着", PALE)
    card(ax, 12.3, 2.7, 3, 1.4, "M1\n切削が完了", PALE)
    for i, row in enumerate(rows[:4]):
        left = 1.7 if i < 2 else 7
        y = 4.25 if i % 2 == 0 else 1.15
        sign = 1 if i % 2 == 0 else -1
        edge = 2.7 + sign * 0.76
        ax.plot([left+0.4, left+0.4, left+4.9], [edge, y, y], color=INK, lw=1.6)
        arrow(ax, (left+4.9, y), (left+4.9, edge))
        mode = row["operation"].split("（")[-1].rstrip("）")
        label(ax, left+2.65, y + sign*0.57, f'{row["id"]}   {mode}', GREEN)
        label(ax, left+2.65, y - sign*0.38,
              f'{int(row["cost_yen"]):,}円 ／ {row["elapsed_h"]}時間 ／ {row["qa_min"]}分', GOLD, 11)
    save(fig, "choices.png")


if __name__ == "__main__":
    fonts = ["Meiryo", "Yu Gothic", "Noto Sans CJK JP", "Hiragino Sans"]
    plt.rcParams["font.family"] = next(f for f in fonts if f in font_manager.get_font_names())
    fixture()
    workflow()
    with (ROOT / "quotes.csv").open(encoding="utf-8") as source:
        choices(list(csv.DictReader(source)))
