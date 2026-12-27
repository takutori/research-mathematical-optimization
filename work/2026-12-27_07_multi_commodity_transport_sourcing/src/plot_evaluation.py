"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "grid": "需要と切替の時間",
    "lots": "最低ロット",
    "value": "時間と作れる製品を増やしたときの効果",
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
    cases, grid, lots, value = (data[n] for n in ("scenarios", "grid", "lots", "value"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    served = solved[solved["rule_missing"] == 0]
    saving = 100 * (1 - served["cost_yen"] / served["rule_cost_yen"])

    def cross(column, scale):
        table = grid.assign(v=grid[column] / scale).pivot(index="level", columns="setup", values="v")
        table.columns = [f"{v:g}倍" for v in table.columns]
        table.index = [f"{v:g}倍" for v in table.index]
        return table

    hours = value[value["change"].str.contains("10時間")]
    ok = lots[lots["status"] == "最適"]
    times = 1000 * cases["response_seconds"]
    return {
        "結果の評価": [
            charts.histogram(
                f"現行ルールでも届く{len(served)}条件で、費用は中央値{saving.median():.1f}%下がる",
                "費用の削減率（%）",
                saving,
                2,
                "%",
            ),
            charts.heatmap(
                "切替が長いほど、少しの需要増で計画が立たなくなる（最小費用）",
                "切替の時間と費用",
                "需要",
                cross("cost_yen", 1e6),
                "百万円",
            ),
            charts.heatmap(
                "切替が長いほど、また需要が増えるほど、作る製品を絞る（切替の回数）",
                "切替の時間と費用",
                "需要",
                cross("setups", 1),
                "回",
                ".0f",
            ),
            charts.lines(
                "最低ロットを上げると、運賃が増えて切替が減る",
                "最低ロット（枚）",
                "費用（百万円）",
                {
                    "運賃": (ok["min_pallets"], ok["freight_yen"] / 1e6),
                    "切替": (ok["min_pallets"], ok["setup_yen"] / 1e6),
                },
                "百万円",
            ),
            charts.grouped(
                "時間の価値は、需要が1.1倍になると大きく上がる",
                "10時間増やして減る費用（千円）",
                [c.split("の")[0] for c in hours[hours["level"] == 1]["change"]],
                {
                    f"需要{level:g}倍": hours[hours["level"] == level]["saving_yen"] / 1000
                    for level in (1.0, 1.1)
                },
                "千円",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"計画が立たない{len(failed)}件の原因",
                "条件数",
                [
                    "需要が最低ロットに届かない製品がある",
                    "最低ロットをなくしても時間が足りない",
                    "最低ロットと時間の組合せ",
                ],
                [
                    int(failed["cause_lot"].sum()),
                    int(failed["cause_time"].sum()),
                    int((~failed["cause_lot"].astype(bool) & ~failed["cause_time"].astype(bool)).sum()),
                ],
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
                f"どの条件も{times.max() / 1000:.0f}秒以内に回答できる",
                "1条件の応答時間（ミリ秒、原因の診断を含む）",
                times,
                100,
                "ミリ秒",
            ),
            charts.times(
                "製品を48種類に増やしても、1秒かからずに解ける",
                "製品の種類",
                data["scaling"]["products"],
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
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "飲料の生産と配送の分担の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
