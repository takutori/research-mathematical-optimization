"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "plan": "ハブの数と、使えるハブの数",
    "discount": "ハブの間の費用",
    "drift": "荷物量の見込み違い",
    "trouble": "運び方が作れない条件",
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
    cases, plan, cheap, size = (data[n] for n in ("scenarios", "plan", "discount", "scaling"))
    failed = cases[cases["status"] == "実行不能"]
    one, two = (cheap[cheap["links"] == n] for n in (1, 2))
    base = plan[(plan["links"] == 2) & (plan["status"] == "最適")]
    groups = {
        name: size[size["slack"].astype(str) == key].groupby("offices")["seconds"].median()
        for name, key in (("能力の上限なし", "なし"), ("能力に2割の余裕", "1.2"))
    }
    found = {
        "結果の評価": [
            charts.lines(
                "使えるハブを2か所にすると下がり、3か所目の効果は小さい",
                "置くハブの数（か所）",
                "1日の費用（万円）",
                {
                    f"{n}か所まで使う": (rows["hubs"], rows["value"] / 1e4)
                    for n, rows in plan[(plan["links"] < 4) & (plan["status"] == "最適")].groupby("links")
                },
                "万円",
            ),
            charts.lines(
                "ハブを増やすと、集荷と配達は減り、ハブの間は増えていく",
                "置くハブの数（か所、2か所まで使う）",
                "1日の費用（万円）",
                {
                    name: (base["hubs"], base[key] / 1e4)
                    for name, key in (("集荷", "collect"), ("ハブの間", "trunk"), ("配達", "deliver"))
                },
                "万円",
            ),
            charts.lines(
                "ハブの間が高いほど、二つのハブを使い分ける効果が大きい",
                "ハブの間の費用（円/台・km。集荷と配達は20円）",
                "1日の費用（万円）",
                {
                    "1か所だけ使う": (one["trunk_yen"], one["value"] / 1e4),
                    "2か所まで使う": (two["trunk_yen"], two["value"] / 1e4),
                },
                "万円",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"運び方が作れない{len(failed)}件のうち、その対応だけで作れる件数",
                "条件数",
                RELAX,
                [int(failed[f"need_{name}"].notna().sum()) for name in RELAX],
                "件",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"どの条件も{cases['response_seconds'].max():.2f}秒以内に回答できる",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.02,
                "秒",
            ),
            charts.lines(
                "営業所が増えると、時間も延びる",
                "営業所の数（ハブの候補6か所）",
                "求解時間の中央値（秒）",
                {name: (rows.index, rows) for name, rows in groups.items()},
                "秒",
            ),
        ],
    }
    for fig in found["結果の評価"][:2]:
        fig.update_xaxes(dtick=1)
    return found


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("運び方が作れた条件", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "ハブの配置の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
