"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .diagnose import DELAY
from .report import PLAN
from .solver import RELAX, ROOT, ROUTE_LIMIT

LABELS = {
    "stages": "条件を一つずつ足す",
    "sweep": "条件を一つずつ変える",
    "delay": "時間が計画からずれたとき",
    "scenarios": "条件ごとの結果",
    "trouble": "納品できない条件",
    "scaling": "店の数と計算時間",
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
    stages, sweep, delay, cases = (data[n] for n in ("stages", "sweep", "delay", "scenarios"))
    solved = cases[cases["status"] == "最適"]
    failed = cases[cases["status"] == "実行不能"]
    both = solved[solved["hand_cost"].notna()]

    def cost(title, x_title, factor):
        part = sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]
        series = {
            "提案": (part["level"], part["cost"]),
            "今のやり方": (part["level"], part["hand_cost"]),
        }
        return charts.lines(title, x_title, "1日の費用（円）", series, "円")

    needs = {
        n: pd.to_numeric(failed[f"need_{n}"], errors="coerce").notna().sum()
        for n in (*RELAX, DELAY)
    }
    names = list(stages["stage"].unique())
    size = data["scaling"]
    return {
        "結果の評価": [
            charts.lines(
                "条件を足すと費用は上がり、車庫を2つにすると下がる",
                "条件",
                "1日の費用（円）",
                {
                    p: (names, stages[stages["depots"] == p]["cost"])
                    for p in stages["depots"].unique()
                },
                "円",
            ),
            charts.histogram(
                "提案は、今のやり方より安い",
                "今のやり方からの費用の減り（%）",
                100 * (1 - both["cost"] / both["hand_cost"]),
                2,
                "%",
            ),
            cost("積載量が大きいほど、台数が減って安くなる", "積載量（かご車の台数）", "積載量"),
            cost("約束の幅を狭めると、高くなる", "時間帯を前後に広げる量（分）", "約束の幅"),
            cost("移動時間と費用", "移動時間（基本条件を100とした割合）", "移動時間"),
            cost("勤務時間が短いと、急に高くなる", "1台の勤務時間の上限（分）", "勤務時間"),
            charts.lines(
                "1割の余裕を見た計画は、ほとんど遅れない",
                "移動と荷降ろしの時間のずれの幅（±%）",
                "約束に1店でも遅れる割合（%）",
                {
                    n: (delay["width"], 100 * delay[f"late_{n}"])
                    for n in ("提案", "1割の余裕", "今のやり方")
                },
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"納品できない{len(failed)}件のうち、その対応だけで納品できる件数",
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
                f"店が増えると、ルートの数が制限版の上限（{ROUTE_LIMIT:,}個）を超える",
                "店の数",
                "書き出したルートの数（中央値）",
                {
                    f"1台が回るのは{s}店まで": (
                        part["stores"].unique(),
                        part.groupby("stores")["routes"].median(),
                    )
                    for s, part in size.groupby("max_stops")
                },
                "本",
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
    charts.export(path, "食品卸の店舗配送の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
