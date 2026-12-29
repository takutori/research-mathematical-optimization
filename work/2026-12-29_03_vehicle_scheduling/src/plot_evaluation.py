"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import RELAX, ROOT

LABELS = {
    "sweep": "条件を一つずつ変える",
    "more": "台数を増やしてよいとき",
    "shift": "1本の便を動かす",
    "shift_two": "2本の便を動かす",
    "delay": "便が遅れたとき",
    "scenarios": "条件ごとの結果",
    "trouble": "走らせられない条件",
    "scaling": "便の数と計算時間",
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
    sweep, more, late, cases, scale = (
        data[n] for n in ("sweep", "more", "delay", "scenarios", "scaling")
    )
    failed = cases[cases["status"] == "実行不能"]
    ready = sweep[sweep["factor"] == "準備の時間（分）"]
    gap = (cases["one_kind_buses"] - cases["at_once"]).value_counts().sort_index()
    needs = {n: pd.to_numeric(failed[f"need_{n}"], errors="coerce").notna().sum() for n in RELAX}
    group = scale.dropna(subset=["seconds"]).groupby("trips")
    return {
        "結果の評価": [
            charts.bars(
                "同時に走る便の数だけでは、必要な台数は分からない（100日）",
                "日数",
                [f"同時に走る便の数より{k}台多い" if k else "同じ" for k in gap.index],
                [int(v) for v in gap],
                "日",
            ),
            charts.lines(
                "準備の時間と、必要な台数",
                "準備の時間（分）",
                "台数（台）",
                {
                    "提案": (ready["level"], ready["buses"]),
                    "今のやり方": (ready["level"], ready["hand_buses"]),
                },
                "台",
            ),
            charts.bars(
                "台数を1台増やすと、空車の移動は24分だけ減る",
                "空車の移動（分）",
                [f"{n}台" for n in more["buses"].drop_duplicates()],
                list(more.drop_duplicates("buses")["empty"]),
                "分",
            ),
            charts.lines(
                "台数を増やさずに、遅れにくい計画にできる",
                "便の終わりの遅れの最大（分）",
                "次の便の出発が、1本でも遅れる割合（%）",
                {
                    n: (late["most"], 100 * late[f"late_{n}"])
                    for n in ("提案", "今のやり方", "余裕10分の計画")
                },
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"走らせられない{len(failed)}日のうち、その対応だけで足りる日数",
                "日数",
                list(needs),
                [int(v) for v in needs.values()],
                "日",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"最も長い条件で{cases['response_seconds'].max():.2f}秒",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.01,
                "秒",
            ),
            charts.lines(
                "便が増えると、変数の数が先に上限に近づく",
                "便の数（3例の中央値）",
                "変数の数（個）",
                {"変数の数": (list(group.groups), group["variables"].median())},
                "個",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    same = (cases["one_kind_buses"] == cases["apart"]).sum()
    tiles = [
        ("最適と確定した計画", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("Dilworthの定理と一致", f"{same} / {len(cases)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    charts.export(path, "貸切バスの運行計画の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
