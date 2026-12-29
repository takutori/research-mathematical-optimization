"""説明図に共通する、箱と矢印の部品。"""

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

INK, GREEN, GOLD, PALE, BLUE = "#16334b", "#006c63", "#a34a16", "#e2f3f0", "#eaf0f8"


def canvas(width, height):
    """軸のない描画面を作り、日本語の書体を選ぶ。

    Parameters
    ----------
    width, height : float
        大きさ（インチ）。座標の範囲も同じにする。

    Returns
    -------
    tuple
        Matplotlib の図と軸。
    """
    names = font_manager.get_font_names()
    fonts = ["Meiryo", "Yu Gothic", "Noto Sans CJK JP", "Hiragino Sans"]
    plt.rcParams["font.family"] = next(f for f in fonts if f in names)
    fig, ax = plt.subplots(figsize=(width, height))
    ax.set(xlim=(0, width), ylim=(0, height))
    ax.axis("off")
    return fig, ax


def box(ax, x, y, width, height, text, color=BLUE, size=12):
    """角の丸い箱と、中央の文字を描く。

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        描画先。
    x, y, width, height : float
        箱の中心と大きさ。
    text, color : str
        箱の文字と色。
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


def arrow(ax, start, end, color=INK, style="-", width=1.8):
    """始点から終点へ矢印を描く。

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        描画先。
    start, end : tuple of float
        両端の位置。
    color, style : str
        線の色と種類。
    width : float
        線の太さ。
    """
    ax.annotate(
        "",
        end,
        start,
        arrowprops={
            "arrowstyle": "-|>",
            "lw": width,
            "color": color,
            "linestyle": style,
        },
        zorder=1,
    )


def save(fig, path):
    """図を PNG に保存して閉じる。

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        図。
    path : pathlib.Path
        保存先。
    """
    path.parent.mkdir(exist_ok=True)
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
