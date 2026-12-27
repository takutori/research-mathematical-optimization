"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "grid": "荷物の量と便の上限",
    "handling": "積み替えの費用",
    "sizes": "車の大きさ",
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
    cases, grid, sizes, scaling = (data[n] for n in ("scenarios", "grid", "sizes", "scaling"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    saving = 100 * (1 - solved["cost_yen"] / solved["rule_cost_yen"])
    gap = 100 * (1 - solved["lp_cost_yen"] / solved["cost_yen"])
    table = grid.assign(v=grid["cost_yen"] / 1e6).pivot(
        index="level", columns="trip_limit", values="v"
    )
    table.columns = [f"{v}便" for v in table.columns]
    table.index = [f"{v:g}倍" for v in table.index]
    wide = grid[grid["trip_limit"] == grid["trip_limit"].max()]
    times = 1000 * cases["response_seconds"]
    strong = scaling[scaling["strong"].astype(str) == "True"]
    middle = scaling.assign(strong=scaling["strong"].astype(str)).pivot_table(
        index="shipments", columns="strong", values="solve_seconds", aggfunc="median"
    )
    return {
        "結果の評価": [
            charts.histogram(
                f"荷物をまとめると、費用は中央値{saving.median():.1f}%下がる",
                "現行ルールからの費用の削減率（%）",
                saving,
                1,
                "%",
            ),
            charts.heatmap(
                "便の上限は、計画が立つかどうかを決める。余らせても費用は変わらない",
                "1週間の便の上限",
                "荷物の量",
                table,
                "百万円",
                ".2f",
            ),
            charts.lines(
                "荷物が増えるほど、積載率は上がる",
                "荷物の量（基本の値に対する倍率）",
                "平均積載率（%）",
                {"積載率": (wide["level"], wide["load_percent"])},
                "%",
            ),
            charts.bars(
                "大きい車ほど安いが、積載率は下がる",
                "1週間の費用（百万円）",
                [
                    f"{s}枚積み（積載率{v:.0f}%）"
                    for s, v in zip(sizes["size"], sizes["load_percent"], strict=True)
                ],
                sizes["cost_yen"] / 1e6,
                "百万円",
            ),
            charts.histogram(
                f"整数の条件を外すと、費用を中央値{gap.median():.1f}%少なく見積もる",
                "整数の答えに対する、見積もりの不足（%）",
                gap,
                1,
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"計画が立たない{len(failed)}件の原因（重なりを含む）",
                "条件数",
                ["便の上限が足りない", "着車の上限を必ず超える", "区間が切れて届かない"],
                [int(failed[c].sum()) for c in ("cause_trips", "cause_arrivals", "cause_lanes")],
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
                f"どの条件も{times.max() / 1000:.1f}秒以内に回答できる",
                "1条件の応答時間（ミリ秒、原因の診断を含む）",
                times,
                50,
                "ミリ秒",
            ),
            charts.times(
                "荷物が増えると、求解時間は大きく伸びる",
                "荷物の種類（工場と倉庫の組）",
                strong["shipments"],
                strong["solve_seconds"],
                8,
            ),
            charts.lines(
                "強い不等式の有無で、はっきりした差は出なかった",
                "荷物の種類（工場と倉庫の組）",
                "求解時間の中央値（秒）",
                {
                    "強い不等式あり": (middle.index, middle["True"]),
                    "なし": (middle.index, middle["False"]),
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
    tiles = [
        ("計画が立った条件", f"{len(solved)} / {len(cases)} 件"),
        ("現行ルールで上限を守れる条件", f"{cases['rule_ok'].sum()} 件"),
        ("要望の検算に合格", f"{(solved['audit_ok'].astype(str) == 'True').sum()} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "定期便の区間と便数の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
