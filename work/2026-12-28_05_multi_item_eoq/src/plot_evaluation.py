"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "misjudged": "使う量の見込み違い",
    "trouble": "計画が立たない条件",
    "scaling": "規模と計算時間",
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
    cases, sweep, wrong = (data[n] for n in ("scenarios", "sweep", "misjudged"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]

    def rows(factor):
        return sweep[(sweep["factor"] == factor) & sweep["value"].notna()]

    floor, order = rows("倉庫の広さ"), rows("発注の費用")
    apart = floor[floor["together"].notna()]
    near = wrong[wrong["rate"].between(50, 200)]
    size = data["scaling"].groupby("items")["seconds"]
    saving = charts.histogram(
        "ほとんどの条件で、今のやり方より安い（0より左は、要望を守るために高くなる条件）",
        "今のやり方より低い割合（%）",
        100 * (1 - solved["value"] / solved["rule"]),
        2,
        "%",
    )
    # 高くなる条件も見えるように、区間を負の側から始める。
    saving.update_traces(xbins_start=-8)
    return {
        "結果の評価": [
            charts.lines(
                "届く週をずらすと、狭い倉庫でも計画が立ち、費用も低い",
                "倉庫の広さ（m²）",
                "1週間の費用（円）",
                {
                    "届く週をずらす（採用）": (floor["level"], floor["value"]),
                    "全品目が同時に届くとみなす": (apart["level"], apart["together"]),
                },
                "円",
            ),
            charts.lines(
                "倉庫に限りがあるので、発注の費用が16倍でも、間隔は1.5倍ほどにしか延びない",
                "発注の費用（基本条件を100とした割合）",
                "全品目の間隔の平均（週）",
                {"間隔": (order["level"], order["cycle"])},
                "週",
            ),
            charts.lines(
                "使う量を2割読み違えても、費用はほとんど増えない",
                "読んだ量（実際を100とした割合）",
                "最も良い計画より増える費用（%）",
                {
                    "この案件の品目": (near["rate"], 100 * (near["actual"] / near["best"] - 1)),
                    "式での値（間隔が実数のとき）": (near["rate"], 100 * near["theory"]),
                },
                "%",
            ),
            saving,
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"計画が立たない{len(failed)}件のうち、その対応だけで立つ件数",
                "条件数",
                RELAX,
                [int(failed[f"need_{name}"].notna().sum()) for name in RELAX],
                "件",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"どの条件も{cases['response_seconds'].max():.1f}秒以内に回答できる",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.1,
                "秒",
            ),
            charts.lines(
                "品目の数と求解時間（制限時間は20秒）",
                "品目の数",
                "求解時間（秒）",
                {
                    "中央値": (size.median().index, size.median()),
                    "最大": (size.max().index, size.max()),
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
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    saving = 1 - solved["value"] / solved["rule"]
    tiles = [
        ("計画が立った条件", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("今のやり方からの減り方", f"中央値 {saving.median():.0%}"),
        ("応答時間の中央値", f"{cases['response_seconds'].median():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "複数品目の発注量の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
