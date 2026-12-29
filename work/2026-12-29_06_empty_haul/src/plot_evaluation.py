"""検証結果の CSV から、空走行・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .diagnose import RELAX
from .report import PLAN
from .solver import ROOT

LABELS = {
    "days": "便の数が変わる200日",
    "partners": "加わる荷主の数を変える",
    "hours": "1日の上限を変える",
    "fleet": "台数を変える",
    "trouble": "運びきれない条件",
    "scaling": "便の種類と計算時間",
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
    joined = data["partners"].groupby("partners")[["loaded_km", "empty_km", "flow_km"]].sum()
    hours = data["hours"][data["hours"]["status"] == "最適"]
    days, fleet, scaling = data["days"], data["fleet"], data["scaling"]
    failed = days[days["status"] == "実行不能"]
    pools = {h: g.groupby("kinds")["pool"].median() for h, g in scaling.groupby("drive_limit")}
    rate = {
        name: 100 * joined[c] / (joined[c] + joined["loaded_km"])
        for name, c in (("1日で回れる輪", "empty_km"), ("1日の上限を考えない下界", "flow_km"))
    }
    limit = hours["drive_limit"] / 60
    return {
        "結果の評価": [
            charts.lines(
                "組む荷主が増えるほど、空で走る割合が下がる（各100例の合計）",
                "加わる荷主の数",
                "走る距離のうち、空の割合（%）",
                {n: (joined.index, v) for n, v in rate.items()},
                "%",
            ),
            charts.lines(
                "1日の上限を延ばすと、空走行は下界に近づく",
                "運転時間の上限（時間）。拘束時間の上限は、その4時間上",
                "空で走る距離（km）",
                {
                    "1日で回れる輪": (limit, hours["empty_km"]),
                    "1日の上限を考えない下界": (limit, hours["flow_km"]),
                },
                "km",
            ),
            charts.lines(
                "1日の上限を延ばすと、車も減る",
                "運転時間の上限（時間）。拘束時間の上限は、その4時間上",
                "使う台数",
                {"提案": (limit, hours["trucks"]), "今のやり方": (limit, hours["hand_trucks"])},
                "台",
            ),
        ],
        "インフィージブルの評価": [
            charts.lines(
                "11台を下回ると、外に頼む便が、減らした台数より早く増える",
                "使える車の台数",
                "外に頼む便の数（最小）",
                {"外に頼む便": (fleet["limit"], fleet["outside"])},
                "便",
            ),
            charts.grouped(
                f"運びきれない{len(failed)}日に必要な、最小の量",
                "日数",
                [f"{v}" for v in range(1, 11)],
                {n: [int((failed[f"need_{n}"] == v).sum()) for v in range(1, 11)] for n in RELAX},
                "日",
            ),
        ],
        "計算時間": [
            charts.lines(
                "便の種類が増えると、書き出す輪の数が急に増える（各3例の中央値）",
                "便の種類",
                "書き出した輪の数",
                {f"運転の上限{h // 60}時間": (list(s.index), s) for h, s in pools.items()},
                "本",
            ),
            charts.times(
                "輪が2万本を超えても、応答は2秒以内",
                "書き出した輪の数",
                scaling["pool"],
                scaling["response_seconds"],
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    days = data["days"]
    solved = days[days["status"] == "最適"]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    cut = 1 - solved["empty_km"].sum() / solved["hand_km"].sum()
    tiles = [
        ("運びきれた日", f"{len(solved)} / {len(days)} 日"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 日"),
        ("今のやり方より空走行", f"{100 * cut:.0f}% 減"),
        ("応答時間の最大", f"{days['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    images = [(PLAN[0], ROOT / PLAN[1])]
    path = ROOT / "output/evaluation.html"
    charts.export(path, "空輸送を減らす便の組み合わせの検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
