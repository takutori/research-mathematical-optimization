"""検証結果の CSV から、結果・在庫不足・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "trouble": "在庫が足りない条件",
    "scaling": "注文の種類・本数と計算時間",
}


def load():
    """保存済みの検証結果を読む。

    Returns
    -------
    dict of str to pandas.DataFrame
        検証名ごとの表。steps は、列生成法の反復ごとの記録。
    """
    data = {n: pd.read_csv(ROOT / f"output/evaluation_{n}.csv") for n in LABELS}
    return data | {"steps": pd.read_csv(ROOT / "output/column_generation.csv")}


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
    cases, sweep, steps = data["scenarios"], data["sweep"], data["steps"]

    def factor(title, x_title, name, column="bars", y_title="定尺の本数", unit="本"):
        part = sweep[sweep["factor"] == name]
        series = {"提案": (part["level"], part[column])}
        if column == "bars":
            series["今のやり方"] = (part["level"], part["hand"])
        return charts.lines(title, x_title, y_title, series, unit)

    gap = (cases["bars"] - cases["bound"]).value_counts().sort_index()
    trouble = data["trouble"].dropna(subset=["buy_high"])
    size = data["scaling"]
    kinds = size[size["factor"] == "種類"]
    middle = kinds.groupby("level")[["all_patterns", "patterns"]].median()
    return {
        "列生成法の進み方": [
            charts.lines(
                "上と下から挟み、11回目で一致する（基本条件）",
                "反復",
                "定尺の本数（整数の条件なし）",
                {
                    "その時点の切り方での値": (steps["round"], steps["main_lp"]),
                    "下界": (steps["round"], steps["lower_bound"]),
                },
                "本",
            )
        ],
        "結果の評価": [
            charts.bars(
                f"{len(cases)}件のうち{gap.get(0, 0)}件は下界と一致し、最適と言い切れる",
                "条件数",
                [f"下界との差 {n}本" for n in gap.index],
                gap.tolist(),
                "件",
            ),
            charts.histogram(
                "提案は、今のやり方より本数が同じか少ない",
                "今のやり方より減った本数",
                cases["hand"] - cases["bars"],
                1,
                "本",
            ),
            factor(
                "7m以上の定尺なら、買う長さの合計はほとんど変わらない",
                "定尺の長さ（mm）",
                "定尺の長さ",
                "metres",
                "買う長さの合計（m）",
                "m",
            ),
            factor(
                "1本から取れる本数が4本以下になると、急に増える",
                "1本から取れる本数の上限",
                "1本から取れる本数",
            ),
            factor("切りしろは、50mmまで広げても1本増えるだけ", "切りしろ（mm）", "切りしろ"),
        ],
        "インフィージブルの評価": [
            charts.bars(
                "在庫が足りないときに買い足す本数",
                "買い足す定尺（本）",
                trouble["case"],
                trouble["buy_high"],
                "本",
            )
        ],
        "計算時間": [
            charts.times(
                "注文の種類が増えると、時間が延びる",
                "注文の種類",
                kinds["level"],
                kinds["seconds"],
            ),
            charts.lines(
                "全部の切り方のうち、実際に作るのはごく一部",
                "注文の種類",
                "切り方の数（中央値）",
                {
                    "全部の切り方": (middle.index, middle["all_patterns"]),
                    "列生成法で作った切り方": (middle.index, middle["patterns"]),
                },
                "個",
            ).update_yaxes(type="log", dtick=1),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    tiles = [
        ("下界と一致（最適）", f"{(cases['bars'] == cases['bound']).sum()} / {len(cases)} 件"),
        ("要望の検算に合格", f"{cases['audit_ok'].sum()} / {len(cases)} 件"),
        ("今のやり方より", f"最大 {(cases['hand'] - cases['bars']).max()} 本減"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: data[n] for n in LABELS}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    title = "鉄筋の切り出し（カッティングストック）の検証"
    charts.export(path, title, tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
