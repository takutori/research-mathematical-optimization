"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "closure": "急に通れなくなったとき",
    "trouble": "行けない品が出る条件",
    "scaling": "立ち寄る数と計算時間",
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
    cases, sweep, closed = (data[n] for n in ("scenarios", "sweep", "closure"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    walked = closed[closed["status"] == "最適"]

    def two(title, x_title, factor):
        part = sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]
        group = part.groupby("level")
        series = {
            "提案": (list(group.groups), group["value"].mean()),
            "今のやり方（S字）": (list(group.groups), group["s_value"].mean()),
        }
        return charts.lines(title, x_title, "歩く距離の平均（m）", series, "m")

    size = data["scaling"].groupby("stops")
    return {
        "結果の評価": [
            charts.histogram(
                "提案は、S字より歩く距離が短い",
                "S字より短い割合（%）",
                100 * (1 - solved["value"] / solved["s_value"]),
                5,
                "%",
            ),
            two("品数と、歩く距離", "集める品の数", "品数"),
            two("重い品の割合と、歩く距離", "重い品の割合（%）", "重い品の割合"),
            two("通れない所と、歩く距離", "通れない所の数", "通れない所の数"),
            charts.grouped(
                "真ん中の横の通路があると、短くなる",
                "歩く距離の平均（m）",
                ["なし", "棚3の奥", "棚5の奥", "棚7の奥"],
                {
                    name: sweep[sweep["factor"] == "真ん中の横の通路"].groupby("level")[key].mean()
                    for name, key in (("提案", "value"), ("今のやり方（S字）", "s_value"))
                },
                "m",
            ),
            charts.bars(
                "1か所が急に通れなくなったときの、歩く距離の平均",
                "歩く距離（m）",
                ["通れなくなる前", "順番を決め直す", "提案の順番のまま回り道", "S字のまま回り道"],
                [walked[k].mean() for k in ("before", "again", "提案", "今のやり方")],
                "m",
            ),
        ],
        "インフィージブルの評価": [
            charts.histogram(
                f"行けない品が出た{len(failed)}件で、空ける必要のある場所の数",
                "空ける場所の数",
                failed["opened"],
                1,
                "か所",
            )
        ],
        "計算時間": [
            charts.times(
                "立ち寄る数と求解時間",
                "立ち寄る点の数",
                data["scaling"]["stops"],
                data["scaling"]["seconds"],
                30,
            ),
            charts.lines(
                "後から足した式は、全部を入れる場合に比べて、ごくわずか",
                "立ち寄る点の数",
                "足した部分巡回路除去の式の数（中央値）",
                {"式の数": (list(size.groups), size["cuts"].median())},
                "本",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("最適と確定した計画", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("S字より", f"中央値 {(1 - solved['value'] / solved['s_value']).median():.1%} 減"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    charts.export(path, "倉庫のピッキングの順番の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
