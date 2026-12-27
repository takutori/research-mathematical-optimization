"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "grid": "荷物の量と台数の上限",
    "transfers": "積み替えの回数の上限",
    "capacity": "積み替えの能力",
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
    cases, grid, scaling = (data[n] for n in ("scenarios", "grid", "scaling"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    served = solved[solved["rule_delivers"].astype(str) == "True"]
    saving = 100 * (1 - served["cost_yen"] / served["rule_cost_yen"])
    table = grid.assign(v=grid["cost_yen"] / 1e6).pivot(
        index="level", columns="truck_limit", values="v"
    )
    table.columns = [f"{v}台" for v in table.columns]
    table.index = [f"{v:g}倍" for v in table.index]
    gaps = {
        name: 100 * (1 - solved[column] / solved["cost_yen"])
        for name, column in (("下限の式あり", "lp_cost_yen"), ("なし", "weak_lp_cost_yen"))
    }
    marks = [0.05, 0.25, 0.5, 0.75, 0.95]
    size = scaling.assign(strong=scaling["strong"].astype(str)).pivot_table(
        index="nodes", columns="strong", values="gap_percent", aggfunc="median"
    )
    strong = scaling[scaling["strong"].astype(str) == "True"]
    return {
        "結果の評価": [
            charts.histogram(
                f"行き先表と台数を同時に決めると、費用は中央値{saving.median():.1f}%下がる",
                "現行ルールからの費用の削減率（%）",
                saving,
                2,
                "%",
            ),
            charts.heatmap(
                "台数の上限は、計画が立つかどうかを決める",
                "一晩の台数の上限",
                "荷物の量",
                table,
                "百万円",
                ".2f",
            ),
            charts.lines(
                "台数の下限の式を入れると、整数の条件を外した見積もりが正確になる",
                "200条件の中での順位（%点）",
                "見積もりの不足（%）",
                {name: ([100 * m for m in marks], v.quantile(marks)) for name, v in gaps.items()},
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"計画が立たない{len(failed)}件の原因（重なりを含む）",
                "条件数",
                ["トラックの上限が足りない", "積み替えの能力を必ず超える", "積み替えの回数内では届かない"],
                [int(failed[c].sum()) for c in ("cause_trucks", "cause_capacity", "cause_lanes")],
                "件",
            ),
            charts.bars(
                f"計画が立たない{len(failed)}件のうち、その対応だけで計画が立つ件数",
                "条件数",
                RELAX,
                [int(failed[f"need_{name}"].notna().sum()) for name in RELAX],
                "件",
            ),
        ],
        "計算時間": [
            charts.histogram(
                f"どの条件も{cases['response_seconds'].max():.0f}秒以内に回答できる",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.5,
                "秒",
            ),
            charts.times(
                "拠点の並べ方が違うと、7拠点でも10秒では最適と確定しない",
                "拠点の数",
                strong["nodes"],
                strong["solve_seconds"],
                10,
            ),
            charts.lines(
                "10秒たったときの、最適値との差の上限（3例の中央値）",
                "拠点の数",
                "最適値との差の上限（%）",
                {"下限の式あり": (size.index, size["True"]), "なし": (size.index, size["False"])},
                "%",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    tiles = [
        ("計画が立った条件", f"{len(solved)} / {len(cases)} 件"),
        ("現行ルールで上限を守れる条件", f"{cases['rule_ok'].sum()} 件"),
        ("要望の検算に合格", f"{(solved['audit_ok'].astype(str) == 'True').sum()} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "行き先表とトラックの台数の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
