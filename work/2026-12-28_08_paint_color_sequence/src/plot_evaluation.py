"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "drift": "洗浄時間がずれたとき",
    "missing": "塗れない組を増やしたとき",
    "trouble": "並べられない条件",
    "scaling": "色の数と計算時間",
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
    cases, sweep, drift, gaps = (data[n] for n in ("scenarios", "sweep", "drift", "missing"))
    both = cases[(cases["status"] == "最適") & cases["rule_value"].notna()]

    def rows(factor):
        return sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]

    def two(title, x_title, factor):
        part = rows(factor)
        level = pd.to_numeric(part["level"])
        series = {"提案": (level, part["value"]), "今のやり方": (level, part["rule_value"])}
        return charts.lines(title, x_title, "洗浄の合計（分）", series, "分")

    last = rows("前日の最後の色")
    size, share = data["scaling"].groupby("colors"), gaps.groupby("share")
    sizes = list(size.groups)
    ratio = {
        name: 100 * (data["scaling"][f"bound_{name}"] / data["scaling"]["value"])
        for name in ("割当", "ポテンシャル", "部分巡回路除去")
    }
    return {
        "結果の評価": [
            charts.histogram(
                "提案は、今のやり方より洗浄が短い",
                "今のやり方より短い割合（%）",
                100 * (1 - both["value"] / both["rule_value"]),
                2,
                "%",
            ),
            two(
                "明るい色へ戻る洗浄の長さと、合計の時間",
                "明るい色へ戻る洗浄（基本条件を100とした割合）",
                "明るい色へ戻る洗浄",
            ),
            two(
                "メタリックの後の洗浄と、合計の時間",
                "メタリックの後の洗浄（基本条件を100とした割合）",
                "メタリックの後の洗浄",
            ),
            charts.grouped(
                "前日の最後の色で、今日の洗浄の合計が変わる",
                "洗浄の合計（分）",
                last["level"],
                {"提案": last["value"], "今のやり方": last["rule_value"]},
                "分",
            ),
            charts.lines(
                "洗浄の時間がずれても、提案の順番はあまり悪くならない",
                "切り替えごとの時間のずれ（±%）",
                "決め直した場合との差の平均（分）",
                {n: (drift["width"], drift[f"regret_{n}"]) for n in ("提案", "今のやり方")},
                "分",
            ),
        ],
        "インフィージブルの評価": [
            charts.lines(
                "塗れない組が増えると、ある所から急に並べられなくなる",
                "塗れない組にした割合（%）",
                "並べられる条件の割合（%）",
                {
                    "並べられる": (
                        list(share.groups),
                        100 * share["status"].apply(lambda v: (v == "最適").mean()),
                    )
                },
                "%",
            )
        ],
        "計算時間": [
            charts.lines(
                "整数の条件を外した値は、部分巡回路除去が最も最適値に近い",
                "色の数",
                "最適値に対する割合の平均（%）",
                {n: (sizes, v.groupby(data["scaling"]["colors"]).mean()) for n, v in ratio.items()},
                "%",
            ),
            charts.lines(
                "色の数と求解時間",
                "色の数",
                "求解時間の最大（秒）",
                {
                    "部分巡回路除去": (sizes, size["seconds"].max()),
                    "ポテンシャル": (sizes, size["potential_seconds"].max()),
                },
                "秒",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    both = solved[solved["rule_value"].notna()]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("最適と確定した計画", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("今のやり方より", f"中央値 {(1 - both['value'] / both['rule_value']).median():.1%} 減"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    charts.export(path, "塗装ラインの色の順番の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
