"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "delay": "時間が計画からずれたとき",
    "trouble": "回れない条件",
    "scaling": "客先の数と計算時間",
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
    cases, sweep, delay = (data[n] for n in ("scenarios", "sweep", "delay"))
    failed = cases[cases["status"] == "実行不能"]
    both = cases[(cases["status"] == "最適") & cases["hand_points"].notna()]

    def points(title, x_title, factor):
        part = sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]
        series = {
            "提案": (part["level"], part["points"]),
            "今のやり方": (part["level"], part["hand_points"]),
        }
        return charts.lines(title, x_title, "点の合計", series, "点")

    needs = {n: pd.to_numeric(failed[f"need_{n}"], errors="coerce") for n in RELAX}
    size = data["scaling"].groupby("customers")
    return {
        "結果の評価": [
            charts.histogram(
                "提案は、今のやり方より点が同じか高い",
                "今のやり方より多い点",
                both["points"] - both["hand_points"],
                1,
                "点",
            ),
            points(
                "終業が遅いほど、点は階段状に増える",
                "終業の時刻の変更（分、0が17:30）",
                "終業の時刻",
            ),
            points(
                "約束の幅を広げると、点が増える", "約束の時間帯を前後に広げる量（分）", "約束の幅"
            ),
            points("移動時間と点", "移動時間（基本条件を100とした割合）", "移動時間"),
            points("作業時間と点", "作業時間（基本条件を100とした割合）", "作業時間"),
            charts.lines(
                "時間がずれると、約束に遅れる",
                "移動と作業の時間のずれの幅（±%）",
                "約束に1件でも遅れる割合（%）",
                {
                    n: (delay["width"], 100 * delay[f"late_{n}"])
                    for n in ("提案", "1割の余裕", "今のやり方")
                },
                "%",
            ),
            charts.lines(
                "時間がずれると、終業に間に合わない",
                "移動と作業の時間のずれの幅（±%）",
                "終業に遅れる割合（%）",
                {
                    n: (delay["width"], 100 * delay[f"over_{n}"])
                    for n in ("提案", "1割の余裕", "今のやり方")
                },
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"必須を回りきれない{len(failed)}件のうち、その対応だけで回れると確かめた件数",
                "条件数",
                RELAX,
                [int(need.notna().sum()) for need in needs.values()],
                "件",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"最も長い条件で{cases['response_seconds'].max():.1f}秒",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.5,
                "秒",
            ),
            charts.lines(
                "強い式がないと、客先が増えると時間内に解けない（制限時間は、強い式ありが20秒、なしが5秒）",
                "客先の数",
                "求解時間の中央値（秒）",
                {
                    "強い式を足す": (list(size.groups), size["strong_seconds"].median()),
                    "足さない": (list(size.groups), size["weak_seconds"].median()),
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
    both = solved[solved["hand_points"].notna()]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("最適と確定した計画", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("今のやり方より", f"平均 {(both['points'] - both['hand_points']).mean():.1f} 点増"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    charts.export(path, "保守点検の訪問計画の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
