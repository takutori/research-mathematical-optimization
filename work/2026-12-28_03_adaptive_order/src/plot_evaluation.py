"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "trials": "計画に使っていない期間での成績",
    "present": "今のやり方の成績",
    "sweep": "条件を一つずつ変える",
    "scenarios": "条件ごとの結果",
    "trouble": "計画が立たない条件",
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
    trials, now, sweep, cases = (data[n] for n in ("trials", "present", "sweep", "scenarios"))
    failed = cases[cases["status"] == "実行不能"]

    def rows(name):
        return trials[trials["test"] == name].astype({"level": float})

    def money(name, title, axis):
        t = rows(name)
        series = {
            "計画したときの費用": (t["level"], t["plan_value"]),
            "使っていない期間の費用": (t["level"], t["合計"]),
        }
        return charts.lines(title, axis, "1週間の費用（円）", series, "円")

    cap, aware, blind = map(
        rows, ("計画での不足の上限", "止まる確率（考えに入れる）", "止まる確率（考えに入れない）")
    )
    present = now[now["level"] == 2].iloc[0]
    frontier = charts.lines(
        "不足を減らすほど費用は上がる。どこを選ぶかは、お客さんが決める",
        "使っていない期間での、不足の割合（%）",
        "1週間の費用（円）",
        {
            "提案（計画での上限を0.5〜5%に変えた）": (100 * cap["rate"], cap["合計"]),
            "今のやり方": ([100 * present["rate"]], [present["合計"]]),
        },
        "円",
    )
    stops = charts.lines(
        "止まることを考えに入れて計画すると、不足が減る",
        "仕入れが止まり始める確率（1日あたり、%）",
        "使っていない期間での、不足の割合（%）",
        {
            "考えに入れる": (aware["level"], 100 * aware["rate"]),
            "考えに入れない": (blind["level"], 100 * blind["rate"]),
            "今のやり方": (now["level"], 100 * now["rate"]),
        },
        "%",
    )
    made = trials[trials["test"] == "需要の作り方"]
    source = charts.bars(
        "需要を1日ずつ独立に作ると、使っていない期間で高くなる",
        "使っていない期間の費用（円/週）",
        list(made["level"]),
        list(made["合計"]),
        "円",
    )
    freezer = sweep[(sweep["factor"] == "冷凍庫の上限") & sweep["value"].notna()]
    truck = sweep[(sweep["factor"] == "トラックの上限") & sweep["value"].notna()]
    size = data["scaling"]
    return {
        "結果の評価": [
            money(
                "見る日数",
                "見る日数を増やすと、計画は良く見えるが、実際は良くならない",
                "さかのぼる日数",
            ),
            frontier,
            stops,
            source,
            money(
                "シナリオの数", "シナリオが少ないと、計画は安く見えて、実際は高い", "シナリオの数"
            ),
            charts.lines(
                "冷凍庫とトラックは、ある広さから先は効かない",
                "1回の上限（ケース）",
                "計画したときの費用（円/週）",
                {
                    "冷凍庫": (freezer["level"], freezer["value"]),
                    "トラック": (truck["level"], truck["value"]),
                },
                "円",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"計画が立たない{len(failed)}件のうち、その対応だけで立つ件数",
                "条件数",
                RELAX,
                [int(failed[f"need_{name}"].notna().sum()) for name in RELAX],
                "件",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"どの条件も{cases['response_seconds'].max():.0f}秒以内に回答できる",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                1,
                "秒",
            ),
            charts.lines(
                "時間は、シナリオの数にほぼ比例する",
                "シナリオの数",
                "41通りの曜日を調べる時間（秒）",
                {
                    f"{n}日前まで見る": (t["scenarios"], t["seconds"])
                    for n, t in size.groupby("lags")
                },
                "秒",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases, trials = data["scenarios"], data["trials"]
    solved = cases[cases["status"] == "最適"]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    best = trials[(trials["test"] == "見る日数") & (trials["level"].astype(str) == "1")].iloc[0]
    now = data["present"].query("level == 2").iloc[0]
    tiles = [
        ("提案の費用（使っていない期間）", f"{best['合計']:,.0f} 円/週"),
        ("今のやり方より", f"{1 - best['合計'] / now['合計']:.0%} 減"),
        ("不足の割合（今→提案）", f"{now['rate']:.1%} → {best['rate']:.1%}"),
        ("計画の検算に合格", f"{passed} / {len(solved)} 件"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "適応型の発注の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
