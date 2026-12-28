"""届け方が一つも作れないときの、原因と最小の対応量を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, solve

UNITS = dict(zip(RELAX, ("km", "トン", "社", "トン"), strict=True))


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因から説明への対応。needs は対応から (合計の量, 内訳) への対応で、
    その対応だけでは解決しないとき None、時間内に確定しないとき「未確定」。
    """

    causes: dict
    needs: dict

    def message(self):
        """担当者に返す文を作る。"""
        lines = ["要望をすべて守る届け方はありません。"]
        lines += [f"原因: {text}" for text in self.causes.values()]
        works = {k: v for k, v in self.needs.items() if v and v != "未確定"}
        if works:
            lines.append("次のどれか一つの対応で、全部の得意先に対応できます。")
        for name, (amount, detail) in works.items():
            places = "" if name == RELAX[0] else f"（{'、'.join(n for n, _ in detail)}）"
            lines.append(f"・{name}: {amount:,}{UNITS[name]}{places}")
        for state, text in ((None, "それだけでは解決しないもの"), ("未確定", "時間内に分からないもの")):
            names = [k for k, v in self.needs.items() if v == state]
            if names:
                lines.append(f"{text}: {'、'.join(names)}")
        return "\n".join(lines)


def causes(data):
    """数えるだけで言い切れる原因を探す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict
        原因の名前から説明への対応。
    """
    found = {}
    usable = [j for j, s in data.sites.items() if s.capacity]
    total = sum(c.demand for c in data.customers.values())
    room = sum(s.capacity for s in data.sites.values())
    if total > room:
        found["能力"] = f"量は合計{total:,}トン。候補地を全部使っても{room:,}トン。"
    far = [
        i
        for i in data.customers
        if all(data.distance(i, j) > data.limit_km for j in usable)
    ]
    if far:
        found["距離"] = f"{'、'.join(far)}は、{data.limit_km:g} km以内に使える候補地がありません。"
    big = [i for i, c in data.customers.items() if all(c.demand > s.capacity for s in data.sites.values())]
    if big:
        found["大口"] = f"{'、'.join(big)}の量は、どの倉庫の上限も超えています。"
    return found or {
        "組合せ": "一つの条件では説明できません。距離の届く倉庫の空きが、組合せで足りなくなっています。"
    }


def diagnose(data, limit_s=10):
    """条件を一つずつ緩め、届け方が作れる最小の量を求める。

    Parameters
    ----------
    data : Data
        届け方が作れないと確かめた入力。
    limit_s : float
        対応一つあたりの制限時間（秒）。

    Returns
    -------
    Report
        原因と対応。
    """
    needs = {}
    for name in RELAX:
        found = solve(data, relax=name, limit_s=limit_s)
        if found.status == "最適":
            needs[name] = (sum(v for _, v in found.extra), found.extra)
        else:
            needs[name] = None if found.status == "実行不能" else "未確定"
    return Report(causes(data), needs)
