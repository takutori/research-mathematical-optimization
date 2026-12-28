"""検証結果の CSV から、結果・実行不能・計算時間のグラフを作る。"""

import pandas as pd

from . import charts
from .solver import RELAX, ROOT

LABELS = {
    "scenarios": "条件ごとの結果",
    "moves": "動かせる台数",
    "investment": "床や決まりを一つ変える",
    "mix": "一つの製品だけが増減する",
    "drift": "製品の量のばらつき",
    "trouble": "配置が作れない条件",
    "scaling": "規模と計算時間",
    "tenure": "禁止する長さ",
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
    cases, moves, size = (data[n] for n in ("scenarios", "moves", "scaling"))
    solved, failed = cases[cases["status"] == "最適"], cases[cases["status"] == "実行不能"]
    ruled = solved[solved["rule_ok"]]
    loss = 100 * (ruled["rule"] / ruled["value"] - 1)
    free = data["investment"].sort_values("free").head(6)
    mix = data["mix"].assign(loss=lambda t: 100 * (t["planned"] / t["best"] - 1))
    mix = mix[mix["times"] >= 2].pivot(index="product", columns="times", values="loss")
    mix.columns = [f"{n}倍" for n in mix.columns]
    lengths = data["tenure"]
    best = lengths.groupby("sample")["value"].transform("min")
    gap = (100 * (lengths["value"] / best - 1)).groupby(lengths["tenure"]).mean()
    large = size[size["size"] >= 12]
    rows = [
        f"{n}台・{'総当たり' if d else '工程順'}-{s + 1}"
        for n, d, s in zip(large["size"], large["dense"], large["sample"], strict=True)
    ]
    middle = size.pivot_table(index="size", columns="dense", values="seconds", aggfunc="median")
    light = size.groupby("size")["tabu_seconds"].median()
    speed = charts.lines(
        "条件のない工場では、12台からGurobiの証明が終わらない",
        "設備の台数",
        "時間の中央値（秒、対数）",
        {
            "Gurobi（全部の設備の間に運搬がある）": (middle.index, middle[True]),
            "Gurobi（工程の順に運ぶ）": (middle.index, middle[False]),
            "タブーサーチ（5,000回の入れ替え）": (light.index, light),
        },
        "秒",
    )
    ticks = [0.001, 0.01, 0.1, 1, 10]
    speed.update_yaxes(
        type="log", range=[-2.6, 1.4], tickvals=ticks, ticktext=[f"{v:g}" for v in ticks]
    )
    speed.add_hline(y=10, line={"color": charts.MUTED, "dash": "dot"})
    speed.add_annotation(x=6, y=1.15, text="制限時間10秒", showarrow=False)
    speed.update_layout(margin_t=110)
    return {
        "結果の評価": [
            charts.lines(
                "5台動かすだけで、減らせる量の8割を超える",
                "動かせる台数",
                "1日の運搬量（パレット・m）",
                {
                    "提案": (moves["max_moves"], moves["value"]),
                    "現行ルール": (moves["max_moves"], moves["rule"]),
                },
                "パレット・m",
            ),
            charts.histogram(
                f"現行ルールは、{len(ruled)}条件のうち{(loss > 1e-6).sum()}条件で最適より運搬が多い",
                "最適値より多い割合（%）",
                loss,
                1,
                "%",
            ),
            charts.bars(
                "何台でも動かせるなら、塗装場の移設が一番効く",
                "1日の運搬量（パレット・m）",
                [*free["change"], "今の条件"],
                [*free["free"], data["investment"]["free"].iloc[0]],
                "",
            ),
            charts.heatmap(
                "一つの製品が5倍になっても、提案の配置は最適のまま",
                "その製品の量",
                "",
                mix,
                "%",
            ),
        ],
        "インフィージブルの評価": [
            charts.bars(
                f"配置が作れない{len(failed)}件のうち、その対応だけで作れる件数",
                "条件数",
                RELAX,
                [int(failed[f"need_{name}"].notna().sum()) for name in RELAX],
                "件",
            )
        ],
        "計算時間": [
            charts.histogram(
                f"どの条件も{cases['response_seconds'].max():.1f}秒以内に回答できる",
                "1条件の応答時間（秒、原因の診断を含む）",
                cases["response_seconds"],
                0.1,
                "秒",
            ),
            speed,
            charts.bars(
                "12台以上では、10秒で止めたGurobiの答えがタブーサーチより悪いことが多い",
                "Gurobiの答えが、タブーサーチより多い割合（%）",
                rows,
                100 * (large["value"] / large["tabu"] - 1),
                "%",
            ),
            charts.lines(
                "禁止が短すぎると、良い配置に届きにくい",
                "元の区画へ戻るのを禁じる最短の回数",
                "見つかった最良の値との差の平均（%）",
                {"30台・5工場・種5つ": (gap.index, gap)},
                "%",
            ),
        ],
    }


def main():
    """全図と元データの表を、output/evaluation.html に保存する。"""
    data = load()
    cases = data["scenarios"]
    solved = cases[cases["status"] == "最適"]
    passed = (solved["audit_ok"].astype(str) == "True").sum()
    same = (abs(solved["tabu"] - solved["value"]) < 1e-6).sum()
    tiles = [
        ("配置が作れた条件", f"{len(solved)} / {len(cases)} 件"),
        ("要望の検算に合格", f"{passed} / {len(solved)} 件"),
        ("タブーサーチが最適値と一致", f"{same} / {len(solved)} 件"),
        ("応答時間の最大", f"{cases['response_seconds'].max():.1f} 秒"),
    ]
    tables = {LABELS[n]: t for n, t in data.items()}
    path = ROOT / "output/evaluation.html"
    charts.export(path, "工場レイアウトの検証", tiles, figures(data), tables)


if __name__ == "__main__":
    main()
