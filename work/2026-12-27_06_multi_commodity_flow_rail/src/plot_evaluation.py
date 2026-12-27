"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .diagnose import UNIT
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "grid": "荷物の量とトラックの台数",
    "closures": "区間の不通",
    "value": "枠を足したときの効果",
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
    cases, grid, closures, value = (data[n] for n in ("scenarios", "grid", "closures", "value"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    served = solved[solved["rule_missing"] == 0]
    saving = 100 * (1 - served["cost_yen"] / served["rule_cost_yen"])
    table = (grid.assign(cost=grid["cost_yen"] / 1e6)).pivot(
        index="level", columns="trucks", values="cost"
    )
    table.columns = [f"{v}台" for v in table.columns]
    table.index = [f"{v:g}倍" for v in table.index]
    closed = closures.iloc[1:].sort_values("trucks_needed_over_limit", ascending=False)
    top = value.sort_values("saving_yen", ascending=False).head(8)
    fractional = (solved["lp_fractional"] > 0).sum()
    times = 1000 * cases["response_seconds"]
    return {
        "結果の評価": [
            charts.histogram(
                f"現行ルールでも届く{len(served)}条件で、費用は中央値{saving.median():.1f}%下がる",
                "費用の削減率（%）",
                saving,
                1,
                "%",
            ),
            charts.heatmap(
                "トラックは、荷物を届けられる台数があれば、増やしても費用は下がらない",
                "使えるトラックの台数",
                "荷物の量",
                table,
                "百万円",
                ".1f",
            ),
            charts.bars(
                f"貨車1両分の枠を足すなら、{top['arc'].iloc[0]}が最も効く",
                "1両分の枠で減る費用（千円/週）",
                top["arc"],
                top["saving_yen"] / 1000,
                "千円",
            ),
            charts.histogram(
                f"整数の条件を外すと、{len(solved)}条件のうち{fractional}条件で小数の答えが出る",
                "整数の答えと、整数の条件を外した答えの費用の差（%）",
                100 * (solved["cost_yen"] / solved["lp_cost_yen"] - 1),
                0.25,
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"不通で最も困るのは{closed['closed'].iloc[0]}。トラックの追加が要る台数",
                "今の24台に足す台数",
                closed["closed"],
                closed["trucks_needed_over_limit"],
                "台",
            ),
            charts.bars(
                f"計画が立たない{len(failed)}件のうち、その対応だけで計画が立つ件数",
                "条件数",
                RELAX,
                [int(failed[f"need_{name}"].notna().sum()) for name in RELAX],
                "件",
            ),
            charts.bars(
                "計画が立つまでに必要な、最小の量の中央値",
                "量（単位は項目ごと）",
                [f"{name}（{UNIT[name]}）" for name in RELAX],
                [failed[f"need_{name}"].median() for name in RELAX],
                "",
            ),
        ],
        "計算時間": [
            charts.histogram(
                f"どの条件も{times.max():.0f}ミリ秒以内に回答できる",
                "1条件の応答時間（ミリ秒、原因の診断を含む）",
                times,
                20,
                "ミリ秒",
            ),
            charts.times(
                "荷物が60種類でも、1秒かからずに解ける",
                "荷物の種類",
                data["scaling"]["shipments"],
                data["scaling"]["solve_seconds"],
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
        ("現行ルールで全部届く条件", f"{(solved['rule_missing'] == 0).sum()} 件"),
        ("要望の検算に合格", f"{(solved['audit_ok'].astype(str) == 'True').sum()} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "鉄道コンテナの割り当ての検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
