"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "grid": "注文の数と機械の台数",
    "urgency": "納期の付く注文の割合",
    "mixture": "荒削りと精密の割合",
    "investment": "機械か治具を増やす",
    "scaling": "規模と計算時間",
    "irregular": "規則のない競合",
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
    cases, grid, urgency = (data[n] for n in ("scenarios", "grid", "urgency"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    ruled = solved[solved["rule_ok"]]
    saved = (ruled["rule_used"] - ruled["used"]).value_counts().sort_index()
    table = grid.pivot_table(
        index="orders", columns="machines", values="used", aggfunc="mean", dropna=False
    )
    table.columns = [f"{v}台" for v in table.columns]
    table.index = [f"{v}件" for v in table.index]
    kept = urgency.assign(ok=urgency["status"] == "最適").groupby("urgent")[["ok", "rule_ok"]].sum()
    share = [100 * v for v in kept.index]
    change = data["investment"].set_index("change")["used"]
    picks = ["今のまま", "機械を1台", "J01を1個", "機械1台とJ01を1個"]
    size = data["scaling"][data["scaling"]["ordered"]].pivot_table(
        index="orders", columns="pairwise", values="solve_seconds", aggfunc="median"
    )
    hard = data["irregular"][data["irregular"]["ordered"]]
    names = [f"{o}件-{s + 1}" for o, s in zip(hard["orders"], hard["sample"], strict=True)]
    return {
        "結果の評価": [
            charts.bars(
                f"現行ルールより枠が減るのは、{len(ruled)}条件のうち{(saved[saved.index > 0]).sum()}条件",
                "条件数",
                [f"{n:.0f}枠減る" if n else "同じ" for n in saved.index],
                saved,
                "件",
            ),
            charts.heatmap(
                "機械を6台より増やしても、枠はほとんど減らない",
                "機械の台数",
                "注文の数",
                table,
                "枠",
            ),
            charts.bars(
                "基本条件では、機械と治具J01を両方増やして、初めて1枠減る",
                "動かす枠",
                picks,
                [change[p] for p in picks],
                "枠",
            ),
            charts.lines(
                "納期の付く注文が多いほど、現行ルールは納期を守れなくなる",
                "納期の付く注文の割合（%）",
                "要望をすべて守れた条件（20件中）",
                {"提案": (share, kept["ok"]), "現行ルール": (share, kept["rule_ok"])},
                "件",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"計画が立たない{len(failed)}件の原因（重なりを含む）",
                "条件数",
                ["治具が足りない", "機械が足りない", "条件の組合せ"],
                [int(failed[c].sum()) for c in ("cause_jig", "cause_machine", "cause_mixed")],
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
                f"どの条件も{cases['response_seconds'].max():.2f}秒以内に回答できる",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.01,
                "秒",
            ),
            charts.lines(
                "条件をまとめて書くと、求解時間の伸びが小さい",
                "注文の数",
                "求解時間の中央値（秒）",
                {"まとめて書く": (size.index, size[False]), "2件ずつ書く": (size.index, size[True])},
                "秒",
            ),
            charts.grouped(
                "競合に規則がないと、最大クリークの件数より多くの枠が要ることがある",
                "枠の数",
                names,
                {
                    "最大クリークの件数": hard["bound_clique"],
                    "最適": hard["used"],
                    "競合の多い順に入れる": hard["greedy"],
                },
                "枠",
            ),
            charts.times(
                "規則のない競合では、注文が増えると求解時間が延びる",
                "注文の数",
                hard["orders"],
                hard["solve_seconds"],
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
        ("現行ルールで要望を守れる条件", f"{cases['rule_ok'].sum()} 件"),
        ("要望の検算に合格", f"{(solved['audit_ok'].astype(str) == 'True').sum()} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "注文を入れる半日枠の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
