"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "coverage": "平方根の仮定を確かめる",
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
    cases, sweep, cover = (data[n] for n in ("scenarios", "sweep", "coverage"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]

    def cost(factor, title, axis):
        rows = sweep[(sweep["factor"] == factor) & sweep["value"].notna()]
        series = {
            name: (rows["level"], rows[key] / 1e4)
            for name, key in (("合計", "value"), ("在庫", "stock"), ("棚", "shelf"))
        }
        return charts.lines(title, axis, "1か月の費用（万円）", series, "万円")

    kinds = {
        name: (rows["days"], 100 * rows["covered"])
        for name, rows in cover.groupby("demand", sort=False)
    }
    held = charts.lines(
        "多い日が続く需要では、長い日数に備えるほど、余分が足りなくなる",
        "備える日数",
        "変動が余分に収まる割合（%）",
        kinds,
        "%",
    )
    size = data["scaling"].groupby("products")["seconds"]
    return {
        "結果の評価": [
            cost(
                "納期", "納期を延ばせると、値打ちの低い手前の工程に寄せられる", "納期の増減（日）"
            ),
            cost(
                "棚の数の上限",
                "棚は3か所で十分で、増やしても安くならない",
                "棚を作る工程の数の上限",
            ),
            cost(
                "棚の費用",
                "棚の費用が4倍になっても、棚を作る工程は変わらない",
                "棚の費用（基本条件を100とした割合）",
            ),
            cost(
                "棚の容量", "棚の容量は、7割まで減っても費用がほとんど増えない", "棚の容量（同上）"
            ),
            held,
            charts.histogram(
                "SOS2 の条件を外すと、費用を低く見誤る",
                "正しい費用より低い割合（%）",
                100 * (1 - solved["loose"] / solved["value"]),
                2.5,
                "%",
            ),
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
                0.25,
                "秒",
            ),
            charts.lines(
                "製品の数と求解時間（制限時間は30秒）",
                "製品の数（6工程）",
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
        ("今の持ち方からの減り方", f"中央値 {saving.median():.0%}"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "安全在庫の置き場所の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
