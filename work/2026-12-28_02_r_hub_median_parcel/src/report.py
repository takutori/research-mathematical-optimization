"""ハブと荷物の道順の明細と、ノードとエッジの配置図を作る。"""

import math
from collections import Counter
from dataclasses import replace

import pandas as pd

from . import charts, network
from .solver import ROOT, audit, current_rule, read_data, solve

TRUNK = "#33414f"
# 名前を点の上以外に置くもの。
SIDE = {
    "仙台": (1, 0),
    "東京": (1, -1),
    "静岡": (1, -1),
    "名古屋": (0, -1),
    "大阪": (0, -1),
    "高松": (0, -1),
    "福岡": (-1, 0),
    "鹿児島": (0, -1),
}


def route_rows(data, plans):
    """案ごとの、荷物の道順を表にする。

    Parameters
    ----------
    data : Data
        入力。
    plans : dict of str to tuple
        案の名前から (使うハブ, 荷物の道順) への対応。

    Returns
    -------
    pandas.DataFrame
        1行が、一つの案の、一つの道順。
    """
    return pd.DataFrame(
        {
            "plan": name,
            "from": i,
            "to": j,
            "first_hub": k,
            "last_hub": m,
            "cages": n,
            "yen_per_cage": round(data.cost(i, j, k, m)),
        }
        for name, (_, routes) in plans.items()
        for (i, j, k, m), n in sorted(routes.items())
    )


def use_rows(plans):
    """案ごとの、営業所が使うハブを表にする。引数は案の名前から案への対応。"""
    return pd.DataFrame(
        {"plan": name, "office": i, "hubs": "、".join(used), "is_hub": int(i in used)}
        for name, (uses, _) in plans.items()
        for i, used in uses.items()
    )


def view(data, name, uses, routes, only=None):
    """一つの案を、ノードとエッジの図にする。

    Parameters
    ----------
    data : Data
        入力。
    name : str
        案の名前。
    uses, routes : dict
        使うハブと、荷物の道順。
    only : str, optional
        この営業所から出す荷物だけを描く。

    Returns
    -------
    network.View
        ハブを四角、営業所を丸で表した図。色はハブごとに決め、濃い太線はハブの間。
    """
    color = dict(zip(data.candidates(), network.COLORS, strict=False))
    shown = {key: n for key, n in routes.items() if only in (None, key[0])}
    spoke, trunk = Counter(), Counter()
    for (i, j, k, m), n in shown.items():
        if i != k:
            spoke[i, k] += n
        if j != m:
            spoke[j, m] += n
        if k != m:
            trunk[tuple(sorted((k, m)))] += n
    received = audit(data, uses, routes)["received"]
    nodes = {}
    for i, o in data.offices.items():
        hub = i in received
        main = max(uses[i], key=lambda k: spoke[i, k])
        label = f"{i} {received[i]}台" if hub and not only else i
        nodes[i] = network.Node(
            o.lon * math.cos(math.radians(36)),
            o.lat,
            label,
            color[i] if hub else color[main],
            "square" if hub else "circle",
            18 if hub else 11,
            f"{i}{'（ハブ）' if hub else ''}<br>出す荷物 {data.sent(i)}台"
            f"<br>使うハブ {'、'.join(uses[i])}"
            + (f"<br>受け入れ {received[i]}/{o.capacity}台" if hub else ""),
            shift=SIDE.get(i, (0, 1)),
        )
    thick = 50 if only else 120
    edges = [
        network.Edge(a, b, TRUNK, 2 + n / thick, tip=f"{a}と{b}の間<br>{n}台", bend=0.16)
        for (a, b), n in trunk.items()
    ]
    edges += [
        network.Edge(i, k, color[k], 1.2 + n / (thick / 2), tip=f"{i}と{k}の間<br>{n}台")
        for (i, k), n in spoke.items()
    ]
    legend = [
        ("ハブ（受け入れる台数）", "#555555", "square"),
        ("営業所（色は主に使うハブ）", "#555555", "circle"),
        ("ハブの間", TRUNK, "line"),
        ("営業所とハブの間", network.COLORS[1], "line"),
    ]
    if only:
        cost = sum(n * data.cost(*key) for key, n in shown.items())
        title = f"{name}：{only}から出す荷物、1日{cost / 1e4:,.1f}万円"
    else:
        cost = audit(data, uses, routes)["value"]
        title = f"{name}：1日{cost / 1e4:,.0f}万円"
    return network.View(title, nodes, edges, legend)


def plans_of(data):
    """現行ルールと、使えるハブを1か所、data.links か所にした案を求める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict of str to tuple
        案の名前から (使うハブ, 荷物の道順) への対応。
    """
    one, more = solve(replace(data, links=1)), solve(data)
    return {
        "今のハブ": current_rule(data),
        "ハブを選び直す（1か所だけ使う）": (one.uses, one.routes),
        f"提案（{data.links}か所まで使う）": (more.uses, more.routes),
    }


def busiest(data, uses):
    """ハブではなく、二つ以上のハブを使う営業所のうち、出す荷物の一番多いものを返す。"""
    many = [i for i, used in uses.items() if len(used) > 1 and i not in used]
    return max(many, key=data.sent, default=None)


def main():
    """基本条件を解き、明細と図を output/ に保存する。"""
    data = read_data()
    plans = plans_of(data)
    names = list(plans)
    routes, uses = route_rows(data, plans), use_rows(plans)
    routes.to_csv(ROOT / "output/plans.csv", index=False, encoding="utf-8-sig")
    uses.to_csv(ROOT / "output/hubs.csv", index=False, encoding="utf-8-sig")
    views = [view(data, name, *plan) for name, plan in plans.items()]
    network.still([views[0], views[2]], ROOT / "output/optimal_plan.png", 8.6, 6.2)
    office = busiest(data, plans[names[2]][0])
    zoom = [view(data, name, *plans[name], office) for name in names[1:]]
    network.still(zoom, ROOT / "output/office_route.png", 8.6, 6.2)
    costs = {name: audit(data, *plan) for name, plan in plans.items()}
    now, best = costs[names[0]]["value"], costs[names[2]]["value"]
    tiles = [
        ("1日の費用", f"{best / 1e4:,.0f} 万円"),
        ("今のハブより", f"{1 - best / now:.1%} 減"),
        ("二つのハブを使う営業所", f"{sum(len(u) > 1 for u in plans[names[2]][0].values())} か所"),
        ("最適の保証", "あり"),
    ]
    parts = charts.grouped(
        "どこで費用が減ったか",
        "1日の費用（万円）",
        ["集荷", "ハブの間", "配達"],
        {n: [c[k] / 1e4 for k in ("collect", "trunk", "deliver")] for n, c in costs.items()},
        "万円",
    )
    charts.export(
        ROOT / "output/optimal_plan.html",
        "ハブの配置の最適案",
        tiles,
        {
            "ハブと営業所": [network.interactive(views, names, 2)],
            f"{office}から出す荷物の通り道": [network.interactive(zoom, names[1:], 1)],
            "費用": [parts],
        },
        {"使うハブ": uses, "荷物の道順": routes},
    )


if __name__ == "__main__":
    main()
