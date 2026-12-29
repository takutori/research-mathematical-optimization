"""検証結果の CSV から、余分な走行・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .report import PLAN
from .solver import RELAX, ROOT

LABELS = {
    "ratio": "点検する道の割合を変える",
    "limits": "時間の上限を変える",
    "closures": "通行止めのある日",
    "trouble": "点検しきれない条件",
    "scaling": "道路網の大きさと計算時間",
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
    ratio, limits, closures, scaling = (data[n] for n in ("ratio", "limits", "closures", "scaling"))
    ways = {w: g.groupby("percent") for w, g in ratio.groupby("way")}
    split = ways["ばらばら"]
    percents = list(split.groups)
    failed = closures[closures["status"] == "実行不能"]
    needs = {n: pd.to_numeric(failed[f"need_{n}"], errors="coerce") for n in RELAX}
    sizes = {p: g.groupby("places")["seconds"].median() for p, g in scaling.groupby("percent")}
    return {
        "結果の評価": [
            charts.lines(
                "点検する道が減っても、ばらばらなら余分な走行は減らない（各100例の平均）",
                "点検する道の割合（%）",
                "余分な走行（km）",
                {w: (percents, g["extra_m"].mean() / 1000) for w, g in ways.items()},
                "km",
            ),
            charts.lines(
                "点検する道が2〜3割のとき、最も多くのかたまりに分かれる（ばらばら、各100例の平均）",
                "点検する道の割合（%）",
                "事務所から離れたかたまりの数",
                {"かたまり": (percents, split["islands"].mean())},
                "個",
            ),
            charts.lines(
                "点検する道が多いほど、今のやり方との差が開く（ばらばら、各100例の平均）",
                "点検する道の割合（%）",
                "余分な走行（km）",
                {
                    "提案": (percents, split["extra_m"].mean() / 1000),
                    "今のやり方": (percents, split["hand_m"].mean() / 1000),
                },
                "km",
            ),
            charts.lines(
                "時間の上限を縮めると、点検できる道が階段状に減る（毎日の重点点検）",
                "時間の上限（分）",
                "点検できる本数",
                {"点検できる本数": (limits["limit"], limits["inspected"])},
                "本",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"通行止めで点検しきれない{len(failed)}日のうち、その対応だけで計画が立つ日数",
                "日数",
                RELAX,
                [int(need.notna().sum()) for need in needs.values()],
                "日",
            )
        ],
        "計算時間": [
            charts.lines(
                "離れ離れの少ない道を点検するほうが、全部の道より難しい（各3例の中央値、制限時間10秒）",
                "場所の数",
                "求解時間の中央値（秒）",
                {f"点検する道が{p}%": (list(s.index), s) for p, s in sizes.items()},
                "秒",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    ratio, closures = data["ratio"], data["closures"]
    solved = closures[closures["status"] == "最適"]
    passed = (ratio["audit_ok"].astype(str) == "True").sum()
    passed += (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("最適と確定（割合を変えた例）", f"{(ratio['status'] == '最適').sum()} / {len(ratio)} 件"),
        ("要望の検算に合格", f"{passed} / {len(ratio) + len(solved)} 件"),
        ("通行止めでも計画が立った日", f"{len(solved)} / {len(closures)} 日"),
        ("22か所の町での求解の最大", f"{ratio['seconds'].max():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    images = [(PLAN[0], ROOT / PLAN[1])]
    path = ROOT / "output/evaluation.html"
    charts.export(path, "道路点検の順路の検証", tiles, figures(data), tables, images)


if __name__ == "__main__":
    main()
