"""検証結果の CSV から、空走行・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .diagnose import RELAX
from .report import PLAN
from .solver import ROOT

LABELS = {
    "days": "量が道ごとに変わる100日",
    "fleet": "台数と積載量を変える",
    "amount": "全体の量を変える",
    "trouble": "集めきれない条件",
    "scaling": "町の大きさと計算時間",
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
    fleet, amount, days, scaling = (data[n] for n in ("fleet", "amount", "days", "scaling"))
    grid = fleet.pivot(index="trucks", columns="capacity", values="empty_m") / 1000
    grid = grid.rename(index=lambda t: f"{t}台", columns=lambda q: f"{q:,}kg")
    solved, failed = (days[days["status"] == s] for s in ("最適", "実行不能"))
    fine = amount[amount["status"] == "最適"]
    sizes = {t: g.groupby("places")["seconds"].median() for t, g in scaling.groupby("trucks")}
    return {
        "結果の評価": [
            charts.heatmap(
                "空走行は、積載量で決まる。必要な台数を超えて車を増やしても減らない",
                "1台に積める量（kg）",
                "使える車の台数",
                grid,
                "km",
            ),
            charts.lines(
                "量が減ると、使う台数が減るときに、空走行が大きく下がる",
                "ごみの量（基本条件を100とした割合）",
                "空走行の合計（km）",
                {
                    "提案": (fine["percent"], fine["empty_m"] / 1000),
                    "今のやり方": (fine["percent"], fine["hand_m"] / 1000),
                },
                "km",
            ),
            charts.histogram(
                f"集めきれた{len(solved)}日の空走行は、ほとんど変わらない",
                "空走行の合計（km）",
                solved["empty_m"] / 1000,
                0.5,
                "km",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"集めきれない{len(failed)}日に必要な、最小の量（中央値）",
                "量（kg）",
                ["1台に積める量を増やす", "後日に回す"],
                [failed[f"need_{n}"].median() for n in RELAX[1:]],
                "kg",
            )
        ],
        "計算時間": [
            charts.lines(
                "車が4台になると、時間が延びる（各3例の中央値）",
                "場所の数",
                "求解時間の中央値（秒）",
                {f"{t}台": (list(s.index), s) for t, s in sizes.items()},
                "秒",
            ),
            charts.histogram(
                f"100日のうち、最も長い日で{days['response_seconds'].max():.1f}秒",
                "1日の応答時間（秒、原因の診断を含む）",
                days["response_seconds"],
                0.25,
                "秒",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    days = data["days"]
    solved = days[days["status"] == "最適"]
    both = solved[solved["hand_trucks"] <= 3]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("集めきれた日", f"{len(solved)} / {len(days)} 日"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 日"),
        (
            "今のやり方より空走行",
            f"{100 * (1 - both['empty_m'].sum() / both['hand_m'].sum()):.0f}% 減",
        ),
        ("応答時間の最大", f"{days['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    images = [(PLAN[0], ROOT / PLAN[1])]
    path = ROOT / "output/evaluation.html"
    charts.export(path, "ごみ収集の分担と順路の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
