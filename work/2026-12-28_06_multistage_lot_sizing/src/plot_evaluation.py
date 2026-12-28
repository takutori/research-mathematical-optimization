"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "sweep": "条件を一つずつ変える",
    "surprise": "出荷の予定がずれたとき",
    "trouble": "計画が立たない条件",
    "scaling": "日数と計算時間",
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
    cases, sweep, late = (data[n] for n in ("scenarios", "sweep", "surprise"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    both = solved[solved["stage_value"].notna()]

    def rows(factor):
        return sweep[(sweep["factor"] == factor) & sweep["value"].notna()]

    def parts(title, x_title, factor):
        part = rows(factor)
        series = {
            name: (part["level"], part[key] / 1e4)
            for name, key in (("合計", "value"), ("段取り", "setup"), ("保管", "holding"))
        }
        return charts.lines(title, x_title, "10日間の費用（万円）", series, "万円")

    rates = "（基本条件を100とした割合）"
    rooms = {k: rows(f"{k}の作業時間") for k in ("組立", "塗装", "プレス")}
    size = data["scaling"].groupby("days")
    # 最適値に対する割合は、最適と確定した日数だけで計算する。
    proved = data["scaling"][data["scaling"]["strong_status"] == "最適"].groupby("days")
    # 時間内に決まらなかった「未確定」は、立つ件数に数えない。
    needs = {n: pd.to_numeric(failed[f"need_{n}"], errors="coerce") for n in RELAX}
    return {
        "結果の評価": [
            charts.histogram(
                "全体で決めると、工程ごとに決めるより、どの条件でも安いか同じ",
                "工程ごとに決めるより低い割合（%）",
                100 * (1 - both["value"] / both["stage_value"]),
                1,
                "%",
            ),
            parts(
                "段取りの費用が上がると、まとめて作り、保管が増える",
                f"段取りの費用{rates}",
                "段取りの費用",
            ),
            parts(
                "段取りの時間が2倍になっても、費用はあまり増えない",
                f"段取りの時間{rates}",
                "段取りの時間",
            ),
            parts(
                "出荷が増えると、費用が上がり、やがて計画が立たなくなる", f"出荷量{rates}", "出荷量"
            ),
            charts.lines(
                "塗装とプレスは4割減っても計画が立つが、組立は立たなくなる",
                f"工程の作業時間{rates}",
                "10日間の費用（万円）",
                {k: (part["level"], part["value"] / 1e4) for k, part in rooms.items()},
                "万円",
            ),
            charts.lines(
                "出荷の予定がずれると、余分を持たない計画では、ほとんどの場合に足りなくなる",
                "日ごとの出荷のずれの幅（±%）",
                "10日間に一度でも足りない割合（%）",
                {
                    name: (late["width"], 100 * late[name])
                    for name in ("全体で決める", "工程ごとに決める", "余分を半日分持つ")
                },
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"計画が立たない{len(failed)}件のうち、その対応だけで立つと確かめた件数",
                "条件数",
                RELAX,
                [int(need.notna().sum()) for need in needs.values()],
                "件",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"最も長い条件で{cases['response_seconds'].max():.0f}秒",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                2,
                "秒",
            ),
            charts.lines(
                "強い式を足すと、整数の条件を外した値が、最適値に近づく",
                "計画する日数",
                "最適値に対する割合の平均（%）",
                {
                    "強い式を足す": (list(proved.groups), 100 * proved["strong_relaxed"].mean()),
                    "足さない": (list(proved.groups), 100 * proved["weak_relaxed"].mean()),
                },
                "%",
            ),
            charts.lines(
                "日数と求解時間（制限時間は10秒）",
                "計画する日数",
                "求解時間の中央値（秒）",
                {
                    "強い式を足す": (list(size.groups), size["strong_seconds"].median()),
                    "足さない": (list(size.groups), size["weak_seconds"].median()),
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
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    saving = 1 - solved["value"] / solved["stage_value"]
    tiles = [
        ("最適と確定した計画", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("工程ごとに決めるより", f"中央値 {saving.median():.1%} 減"),
        ("応答時間の中央値", f"{cases['response_seconds'].median():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    images = [(PLAN[0], ROOT / PLAN[1])]
    charts.export(path, "多段階・多品目のロットサイズの検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
