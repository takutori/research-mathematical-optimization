"""倉庫と届け先の明細と、ノードとエッジの配置図を作る。"""

import math

import pandas as pd

from . import charts, network
from .solver import ROOT, audit, current_rule, read_data, solve

# 東京の周りは点が集まるので、この範囲（緯度の度）を引き伸ばして描く。
CENTER, REACH = (35.70, 139.72), 1.4
# 点の右や左に名前を置くもの。書いていなければ、得意先は上、倉庫は下に置く。
SIDE = {
    "東京": (1, 0),
    "さいたま": (1, 1),
    "千葉": (1, -1),
    "横浜": (1, -1),
    "いわき": (1, -1),
    "沼津": (1, 0),
    "郡山倉庫": (1, 0),
    "川越倉庫": (-1, -1),
    "厚木倉庫": (-1, 0),
    "柏倉庫": (1, 1),
    "長岡": (1, 0),
    "静岡": (0, 1),
    "高崎倉庫": (-1, 0),
    "静岡倉庫": (1, -1),
}


def place(point):
    """緯度と経度を、図の上の位置に直す。

    Parameters
    ----------
    point : Customer or Site
        緯度と経度を持つ点。

    Returns
    -------
    tuple of float
        横と縦の位置。東京の周りは引き伸ばすので、距離は正確ではない。
    """
    x = (point.lon - CENTER[1]) * math.cos(math.radians(36))
    y = point.lat - CENTER[0]
    away = math.hypot(x, y)
    if 0 < away < REACH:
        times = (away / REACH) ** -0.45
        x, y = x * times, y * times
    return x, y


def plan_rows(data, plans):
    """案ごとの、どこから何トン届けるかを表にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        案の名前から (置く倉庫, 届ける割合) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が、一つの案の、一つの倉庫から一つの得意先への配送。
    """
    return pd.DataFrame(
        {
            "plan": name,
            "customer": i,
            "site": j,
            "tons": round(part * data.customers[i].demand, 1),
            "km": data.distance(i, j),
            "freight_yen": round(part * data.freight(i, j)),
        }
        for name, (_, share) in plans.items()
        for (i, j), part in share.items()
    )


def site_rows(data, plans):
    """案ごとの、倉庫の使い方を表にする。引数は plan_rows と同じ。"""
    rows = []
    for name, (opened, share) in plans.items():
        load = audit(data, opened, share, True)["load"]
        rows += [
            {
                "plan": name,
                "site": j,
                "opened": int(j in opened),
                "tons": round(load.get(j, 0), 1),
                "capacity_t": s.capacity,
                "fixed_yen": s.fixed if j in opened else 0,
            }
            for j, s in data.sites.items()
        ]
    return pd.DataFrame(rows)


def view(data, name, opened, share):
    """一つの案を、ノードとエッジの図にする。

    Parameters
    ----------
    data : Data
        入力。
    name : str
        案の名前。
    opened : collection of str
        置く倉庫。
    share : dict
        (得意先, 倉庫) から、届ける割合への対応。

    Returns
    -------
    network.View
        倉庫を四角、得意先を丸で表した図。丸の色は、受け持つ倉庫の色。
    """
    found = audit(data, opened, share, True)
    color = dict(zip(data.sites, network.COLORS, strict=False))
    main = {}
    for (i, j), part in sorted(share.items(), key=lambda item: item[1]):
        main[i] = j
    nodes = {}
    for i, c in data.customers.items():
        nodes[i] = network.Node(
            *place(c),
            i,
            color[main[i]],
            size=5 + math.sqrt(c.demand) / 2.2,
            tip=f"{i}<br>1か月{c.demand}トン<br>"
            + "<br>".join(
                f"{j}から{part * c.demand:.0f}トン、{data.distance(i, j):g} km"
                for (a, j), part in share.items()
                if a == i
            ),
            shift=SIDE.get(i, (0, 1)),
        )
    for j, s in data.sites.items():
        used = j in opened
        text = j.removesuffix("倉庫")
        nodes[j] = network.Node(
            *place(s),
            f"{text} {found['load'][j]:.0f}/{s.capacity}t" if used else text,
            color[j] if used else network.OFF,
            "square",
            17 if used else 9,
            f"{j}<br>"
            + (
                f"{found['load'][j]:.0f}トン（上限{s.capacity}トン）"
                f"<br>固定費 月{s.fixed / 1e4:,.0f}万円"
                if used
                else "置かない候補地"
            ),
            not used,
            SIDE.get(j, (0, -1)),
        )
    edges = [
        network.Edge(
            j,
            i,
            color[j],
            1 + part * data.customers[i].demand / 70,
            tip=f"{j}→{i}<br>{part * data.customers[i].demand:.0f}トン × {data.distance(i, j):g} km",
        )
        for (i, j), part in share.items()
    ]
    legend = [
        ("置く倉庫（量/上限）", "#555555", "square"),
        ("置かない候補地", network.OFF, "hollow"),
        ("得意先（大きいほど量が多い）", "#555555", "circle"),
    ]
    legend.append(("東京の周りは引き伸ばして描いた", "#ffffff", "circle"))
    title = f"{name}：月{found['value'] / 1e4:,.0f}万円、倉庫{len(opened)}か所"
    return network.View(title, nodes, edges, legend)


def plans_of(data):
    """現行ルール、提案、納品を分けてよい場合の三つの案を求める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict of str to tuple
        案の名前から (置く倉庫, 届ける割合) への対応。
    """
    best, split = solve(data), solve(data, split=True)
    return {
        "今の倉庫": current_rule(data),
        "提案": (best.opened, best.share),
        "分けて届けてよい場合": (split.opened, split.share),
    }


def switch(data, plans):
    """案をボタンで切り替える配置図を作る。引数は plan_rows と同じ。"""
    views = [view(data, name, *plan) for name, plan in plans.items()]
    return network.interactive(views, list(plans), 1)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    plans = plans_of(data)
    routes, sites = plan_rows(data, plans), site_rows(data, plans)
    routes.to_csv(ROOT / "output/plans.csv", index=False, encoding="utf-8-sig")
    sites.to_csv(ROOT / "output/sites.csv", index=False, encoding="utf-8-sig")
    network.still(
        [view(data, name, *plans[name]) for name in ("今の倉庫", "提案")],
        ROOT / "output/optimal_plan.png",
    )
    network.still(
        [view(data, "分けて届けてよい場合", *plans["分けて届けてよい場合"])],
        ROOT / "output/split_plan.png",
    )
    costs = {name: audit(data, *plan, True) for name, plan in plans.items()}
    now, best = costs["今の倉庫"], costs["提案"]
    tiles = [
        ("1か月の費用", f"{best['value'] / 1e4:,.0f} 万円"),
        ("今の倉庫より", f"{1 - best['value'] / now['value']:.1%} 減"),
        ("倉庫", f"{len(plans['提案'][0])} か所"),
        ("最適の保証", "あり"),
    ]
    split = charts.grouped(
        "固定費と運賃の内訳",
        "1か月の費用（万円）",
        list(plans),
        {
            "固定費": [c["fixed"] / 1e4 for c in costs.values()],
            "運賃": [c["freight"] / 1e4 for c in costs.values()],
        },
        "万円",
    )
    charts.export(
        ROOT / "output/optimal_plan.html",
        "倉庫の配置の最適案",
        tiles,
        {"倉庫と届け先": [switch(data, plans)], "費用": [split]},
        {"届け方": routes, "倉庫": sites},
    )


if __name__ == "__main__":
    main()
