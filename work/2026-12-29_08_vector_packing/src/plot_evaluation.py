"""検証結果の CSV から、費用・積み残し・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import ROOT, SYMMETRY

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "ignoring": "一部の種類だけを見た計画",
    "drift": "見積もりがずれたとき",
    "trouble": "積み切れない条件",
    "scaling": "荷物の数と計算時間",
    "symmetry": "対称性を減らす式の効き目",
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
    cases, sweep, drift = data["scenarios"], data["sweep"], data["drift"]
    both = cases[(cases["status"] == "最適") & (cases["hand_left"] == 0)]

    def cost(title, x_title, factor):
        part = sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]
        hand = part.dropna(subset=["hand_cost"])
        series = {
            "提案": (part["level"], part["cost"] / 10000),
            "今のやり方": (hand["level"], hand["hand_cost"] / 10000),
        }
        return charts.lines(title, x_title, "車の費用（万円）", series, "万円")

    def over(kind):
        return charts.lines(
            f"見積もりがずれたとき、{kind}の上限を超える割合",
            "荷物ごとのずれの幅（±%）",
            "1台でも超える割合（%）",
            {
                name: (drift["width"], 100 * drift[f"over_{kind}_{name}"])
                for name in ("提案", "5%の余裕", "今のやり方")
            },
            "%",
        )

    trouble, nodes = data["trouble"], data["symmetry"]
    size = data["scaling"]
    return {
        "結果の評価": [
            charts.histogram(
                "提案は、今のやり方より費用が同じか安い",
                "今のやり方より減った費用（万円）",
                (both["hand_cost"] - both["cost"]) / 10000,
                1,
                "万円",
            ),
            cost(
                "体積を詰めて積めるほど、費用が下がる",
                "荷台の体積のうち使える割合（%）",
                "体積の使える割合",
            ),
            cost(
                "体積が増えると、すぐに費用が上がる",
                "荷物の体積（基本条件を100とした割合）",
                "荷物の体積",
            ),
            cost(
                "重さは、1割増えても費用が変わらない",
                "荷物の重さ（基本条件を100とした割合）",
                "荷物の重さ",
            ),
            over("体積"),
            over("重さ"),
        ],
        "インフィージブルの評価": [
            charts.grouped(
                "積み切れないとき、その車種だけを増やすなら何台要るか（条件4は、何台でも不可。条件の内容は末尾の表）",
                "追加の台数",
                [f"条件{k}" for k in range(1, len(trouble) + 1)],
                {n: trouble[f"extra_{n}"] for n in ("10t車", "4t車", "2t車")},
                "台",
            )
        ],
        "計算時間": [
            charts.times(
                "荷物が40件でも、1秒かからない", "荷物の数", size["items"], size["seconds"]
            ),
            charts.bars(
                "Gurobi の助けを切ると、対称性を減らす式の効き目が見える",
                "調べた節点の合計（12例）",
                list(SYMMETRY),
                [int(nodes[f"素_{name}_nodes"].sum()) for name in SYMMETRY],
                "個",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    both = solved[solved["hand_left"] == 0]
    saved = 100 * (1 - both["cost"].sum() / both["hand_cost"].sum())
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("全部を積めた日", f"{len(solved)} / {len(cases)} 日"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 日"),
        ("今のやり方より", f"費用 {saved:.0f}% 減"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    title = "トラックの積み合わせ（ベクトルパッキング）の検証"
    charts.export(path, title, tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
