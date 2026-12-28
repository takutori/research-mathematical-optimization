"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "counts": "倉庫の数を決めたとき",
    "sweep": "条件を一つずつ変える",
    "drift": "量の見込み違い",
    "trouble": "届け方が作れない条件",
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
    cases, sweep, size = (data[n] for n in ("scenarios", "sweep", "scaling"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    free = data["counts"].query("free")
    cost = charts.lines(
        "倉庫を増やすと運賃は減り、固定費は増える。合計が最小になる数がある",
        "倉庫の数（上限と距離の要望がないとき）",
        "1か月の費用（万円）",
        {
            name: (free["count"], free[key] / 1e4)
            for name, key in (("合計", "value"), ("固定費", "fixed"), ("運賃", "freight"))
        },
        "万円",
    )

    def number(factor, title, unit):
        rows = sweep[(sweep["factor"] == factor) & (sweep["status"] == "最適")]
        fig = charts.lines(
            title, f"{factor}（{unit}）", "倉庫の数", {"倉庫": (rows["level"], rows["count"])}, "か所"
        )
        fig.update_traces(line_shape="hv")
        fig.update_yaxes(range=[0, 7], dtick=1)
        return fig

    limit = sweep[(sweep["factor"] == "距離の上限") & (sweep["status"] == "最適")]
    wide = size[size["slack"] == 4].groupby("customers")
    tight = size[size["slack"] == 1.5].groupby("customers")

    def gap(group, name):
        lost = group.apply(lambda t: 100 * (1 - t[f"{name}_relaxed"] / t["strong_value"]).mean())
        return lost.index, lost

    speed = charts.lines(
        "得意先が160社でも、時間の中央値は1秒に届かない",
        "得意先の数（候補地10か所）",
        "求解時間の中央値（秒）",
        {
            "能力に余裕（4倍）": (wide.size().index, wide["strong_seconds"].median()),
            "能力がきつい（1.5倍）": (tight.size().index, tight["strong_seconds"].median()),
        },
        "秒",
    )
    bound = charts.lines(
        "能力に余裕があるほど、「置いた倉庫からだけ」を細かく書く効果が大きい",
        "得意先の数",
        "緩和したときの下界が、最適値より低い割合（%）",
        {
            "細かく書く（採用）、余裕4倍": gap(wide, "strong"),
            "まとめて書く、余裕4倍": gap(wide, "weak"),
            "まとめて書く、余裕1.5倍": gap(tight, "weak"),
        },
        "%",
    )
    return {
        "結果の評価": [
            cost,
            number("運賃", "運賃が高いほど、倉庫を増やして近くから届ける", "円/トン・km"),
            number("量", "量が増えると、倉庫も増える", "基本条件を100とした割合"),
            charts.lines(
                "距離の上限を厳しくすると、費用が段階的に上がる",
                "倉庫から得意先までの道のりの上限（km）",
                "1か月の費用（万円）",
                {
                    "1か所から届ける": (limit["level"], limit["value"] / 1e4),
                    "分けて届けてよい": (limit["level"], limit["split"] / 1e4),
                },
                "万円",
            ),
            charts.histogram(
                "「1か所から届ける」ための費用は、多くの条件で2%に届かない",
                "分けて届けてよい場合より高い割合（%）",
                100 * (solved["value"] / solved["split"] - 1),
                0.5,
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"届け方が作れない{len(failed)}件のうち、その対応だけで作れる件数",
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
                0.005,
                "秒",
            ),
            speed,
            bound,
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    tiles = [
        ("届け方が作れた条件", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("選んだ倉庫の数", f"{solved['count'].min():.0f}〜{solved['count'].max():.0f} か所"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.2f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "倉庫の配置の検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
