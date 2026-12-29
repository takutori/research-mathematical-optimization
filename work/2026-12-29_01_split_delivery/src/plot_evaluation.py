"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import RELAX, ROOT

LABELS = {
    "size": "注文の大きさと、分ける効果",
    "sweep": "条件を一つずつ変える",
    "surprise": "当日に注文が増えたとき",
    "scenarios": "条件ごとの結果",
    "trouble": "運べない条件",
    "scaling": "届け先の数と計算時間",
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
    size, sweep, more, cases = (data[n] for n in ("size", "sweep", "surprise", "scenarios"))
    failed = cases[cases["status"] == "実行不能"]
    names = list(size["size"].unique())
    total = size.groupby("size")[["cost", "hand_cost", "trucks", "hand_trucks"]].sum().loc[names]

    def cost(title, x_title, factor):
        part = sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]
        series = {
            "提案": (part["level"], part["cost"]),
            "今のやり方": (part["level"], part["hand_cost"]),
        }
        return charts.lines(title, x_title, "1日の費用（円）", series, "円")

    needs = {n: pd.to_numeric(failed[f"need_{n}"], errors="coerce").notna().sum() for n in RELAX}
    scale = data["scaling"].dropna(subset=["strong_seconds"])
    scale = scale[scale["max_stops"] == 3].groupby("customers")
    return {
        "結果の評価": [
            charts.bars(
                "分ける効果が大きいのは、注文が積載量の半分より少し大きいとき",
                "今のやり方からの費用の減り（%、9件・5例の合計）",
                names,
                (100 * (1 - total["cost"] / total["hand_cost"])).round(1),
                "%",
            ),
            charts.grouped(
                "トラックの台数",
                "台数（9件・5例の合計）",
                names,
                {"提案": total["trucks"], "今のやり方": total["hand_trucks"]},
                "台",
            ),
            cost("荷受けの費用が高いほど、分ける得は減る", "荷受け1回の費用（円）", "荷受けの費用"),
            cost("積載量と費用", "積載量（枚）", "積載量"),
            charts.lines(
                "無駄のない計画ほど、当日の増量に弱い",
                "届け先ごとに、1枚増える確率（%）",
                "同じ行き先のまま運べる割合（%）",
                {
                    n: (more["percent"], 100 * more[f"ok_{n}"])
                    for n in ("提案", "今のやり方", "1枚ずつ空けた計画")
                },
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
                "台数と回数の下限の式を足すと、速くなる（制限時間は5秒、2例の平均）",
                "届け先の数（1台が回るのは3件まで）",
                "求解時間（秒）",
                {
                    "下限の式を足す": (list(scale.groups), scale["strong_seconds"].mean()),
                    "足さない": (list(scale.groups), scale["weak_seconds"].mean()),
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
    both = solved[solved["hand_cost"].notna()]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("最適と確定した計画", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("今のやり方より", f"{100 * (1 - both['cost'].sum() / both['hand_cost'].sum()):.0f}% 安い"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    charts.export(path, "建材の分割配送の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
