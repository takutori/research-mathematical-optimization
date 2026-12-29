"""検証結果の CSV から、使う奥行き・載りきらない条件・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import ROOT, read_data

LABELS = {
    "scenarios": "便ごとの結果",
    "sweep": "条件を一つずつ変える",
    "trouble": "載りきらない条件",
    "scaling": "荷物の数と計算時間",
    "stacking": "3次元の小さな例",
}


def load():
    """保存済みの検証結果を読む。

    Returns
    -------
    dict of str to pandas.DataFrame
        検証名ごとの表。
    """
    return {n: pd.read_csv(ROOT / f"output/evaluation_{n}.csv") for n in LABELS}


def figures(data):
    """報告に載せる図を、章ごとに順に作る。

    Parameters
    ----------
    data : dict of str to pandas.DataFrame
        load の戻り値。

    Returns
    -------
    dict of str to list
        章の見出しごとの図。
    """
    cases, sweep = data["scenarios"], data["sweep"]
    trouble, size, stack = data["trouble"], data["scaling"], data["stacking"]
    depth = read_data().bed[1]

    def used(title, x_title, factor):
        part = sweep[sweep["factor"] == factor]
        level = part["level"].astype(int)
        series = {
            "提案": (level, part["length"]),
            "今のやり方": (level, part["hand"]),
            "面積だけの下界": (level, part["area"]),
        }
        fig = charts.lines(title, x_title, "使う奥行き（cm）", series, "cm")
        line = {"color": charts.INK, "dash": "dot", "width": 1.5}
        fig.add_hline(y=depth, line=line, annotation_text=f"荷台の奥行き {depth}cm")
        return fig

    solved = cases[cases["status"] == "最適"]
    high = stack[(stack["factor"] == "高さ") & (stack["status"] == "最適")]
    unsure = size[size["boxes"] == 10]
    bounds = {
        name: 100 * (unsure[f"{key}_length"] / unsure[f"{key}_bound"] - 1)
        for name, key in (
            ("強い式あり", "strong"),
            ("強い式なし", "weak"),
            ("なし、Big M を10倍", "loose"),
        )
    }
    return {
        "結果の評価": [
            charts.histogram(
                "提案は、今のやり方より短く置ける",
                "今のやり方より短くなった奥行き（cm）",
                cases["hand"] - cases["length"],
                20,
                "cm",
            ),
            used("隙間を広げると、8cmで荷台からはみ出す", "荷物の間に空ける隙間（cm）", "隙間"),
            used("荷台の幅が狭いほど、長い奥行きが要る", "荷台の幅（cm）", "荷台の幅"),
        ],
        "インフィージブルの評価": [
            charts.histogram(
                "最適でも、面積だけの下界より長い奥行きが要る（最適と証明できた便）",
                "最適な奥行き − 面積だけの下界（cm）",
                solved["length"] - solved["area"],
                10,
                "cm",
            ),
            charts.bars(
                "載りきらないとき、足りない奥行き",
                "あと何cm長い荷台なら載るか",
                trouble.dropna(subset=["longer_high"])["case"],
                trouble["longer_high"].dropna(),
                "cm",
            ),
        ],
        "計算時間": [
            charts.times(
                "この例では、荷物が10個になると、10秒では最適と証明できない",
                "荷物の数",
                size["boxes"],
                size["strong_seconds"],
                10,
            ),
            charts.grouped(
                "10個の例：強い式を足すと、10秒後の下界が見つけた値に近づく",
                "下界より何%長いか（0なら最適と証明）",
                [f"例{k + 1}" for k in unsure["sample"]],
                bounds,
                "%",
            ),
        ],
        "3次元の小さな例": [
            charts.lines(
                "天井が230cmになると、6個を2段に積めて奥行きが縮む",
                "天井の高さ（cm）",
                "使う奥行き（cm）",
                {
                    "積み重ねる": (high["level"], high["length"]),
                    "床に並べるだけ": (high["level"], high["flat_length"]),
                    "体積だけの下界": (high["level"], high["volume"]),
                },
                "cm",
            )
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    passed = (cases["audit_ok"].astype(str) == "True").sum()
    known = cases[cases["judge"] != "未確定"]
    tiles = [
        ("載るかを判定できた便", f"{len(known)} / {len(cases)} 便"),
        ("要望の検算に合格", f"{passed} / {len(cases)} 便"),
        ("今のやり方より", f"平均 {(cases['hand'] - cases['length']).mean():.0f}cm 短い"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.0f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    images = [(PLAN[0], ROOT / PLAN[1])]
    title = "荷台への配置（2次元パッキング）の検証"
    path = ROOT / "output/evaluation.html"
    charts.export(path, title, tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
