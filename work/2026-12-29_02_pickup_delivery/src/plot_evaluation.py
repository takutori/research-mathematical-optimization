"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import RELAX, ROOT

LABELS = {
    "stages": "積み方の決まりを変える",
    "size": "荷物の大きさと、積み合わせる効果",
    "sweep": "条件を一つずつ変える",
    "delay": "予定より時間がかかったとき",
    "scenarios": "条件ごとの結果",
    "trouble": "運べない条件",
    "scaling": "荷物の数と計算時間",
}


def load():
    """保存済みの検証結果を、検証名ごとの表として読む。"""
    return {n: pd.read_csv(ROOT / f"output/evaluation_{n}.csv") for n in LABELS}


def figures(data):
    """報告に載せる図を、章の見出しごとに順に作る。

    Parameters
    ----------
    data : dict of str to pandas.DataFrame
        load の戻り値。

    Returns
    -------
    dict of str to list
        章の見出しごとの図。
    """
    stages, size, sweep, late, cases, scale = (
        data[n] for n in ("stages", "size", "sweep", "delay", "scenarios", "scaling")
    )
    failed = cases[cases["status"] == "実行不能"]
    names = list(size["size"].unique())
    total = size.groupby("size")[["cost", "old_cost"]].sum().loc[names]

    def cost(title, factor):
        part = sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]
        series = {
            "提案": (part["level"], part["cost"]),
            "積み合わせない": (part["level"], part["old_cost"]),
        }
        return charts.lines(title, factor, "1日の費用（円）", series, "円")

    needs = {n: pd.to_numeric(failed[f"need_{n}"], errors="coerce").notna().sum() for n in RELAX}
    group = scale[scale["max_jobs"] == 4].groupby("jobs")
    return {
        "結果の評価": [
            charts.bars(
                "「荷物の合計を上限以下に」と決めると、費用が2倍近くになる",
                "1日の費用（円、台数の上限なし）",
                list(stages["rule"]),
                list(stages["cost"]),
                "円",
            ),
            charts.bars(
                "積み合わせる効果が大きいのは、荷物が小さいとき",
                "積み合わせない案からの費用の減り（%、12個・10例の合計）",
                names,
                (100 * (1 - total["cost"] / total["old_cost"])).round(1),
                "%",
            ),
            cost("納期と費用。3台から4台に増える所で大きく動く", "納期をずらす（分）"),
            cost("移動時間と費用", "移動時間の倍率"),
            charts.lines(
                "予定より時間がかかったとき、1つでも遅れる割合",
                "移動と作業の時間のずれの幅（±%）",
                "遅れが出る割合（%）",
                {n: (late["percent"], 100 * late[f"late_{n}"]) for n in ("提案", "積み合わせない")},
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"運べない{len(failed)}件のうち、その対応だけで運べる件数",
                "条件数",
                list(needs),
                [int(v) for v in needs.values()],
                "件",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"最も長い条件で{cases['response_seconds'].max():.1f}秒",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.1,
                "秒",
            ),
            charts.lines(
                "荷物が増えると、ルートの数が先に上限に近づく",
                "荷物の数（1台に4個まで、3例の中央値）",
                "ルートの数（本）",
                {"ルートの数": (list(group.groups), group["routes"].median())},
                "本",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    both = solved[solved["old_cost"].notna()]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    rate = 100 * (1 - both["cost"].sum() / both["old_cost"].sum())
    tiles = [
        ("最適と確定した計画", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("積み合わせない案より", f"{rate:.0f}% 安い"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    charts.export(path, "工場間の部品輸送の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
