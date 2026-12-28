"""運び方が一つも作れないときの、原因と最小の対応量を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, solve

UNITS = dict(zip(RELAX, ("か所", "か所", "台"), strict=True))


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
        lines = ["すべての荷物を運ぶ方法はありません。"]
        lines += [f"原因: {text}" for text in self.causes.values()]
        works = {k: v for k, v in self.needs.items() if v and v != "未確定"}
        if works:
            lines.append("次のどれか一つの対応で、すべて運べます。")
        for name, (amount, detail) in works.items():
            places = f"（{'、'.join(n for n, _ in detail)}）" if name == RELAX[2] else ""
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
    names = data.candidates()
    if data.hubs > len(names):
        return {"候補": f"ハブを{data.hubs}か所置くのに、候補は{len(names)}か所。"}
    total = sum(data.flows.values())
    rooms = sorted((data.offices[k].capacity for k in names), reverse=True)
    if total > sum(rooms[: data.hubs]):
        room = sum(rooms[: data.hubs])
        return {"能力": f"荷物は{total:,}台。能力の大きい{data.hubs}か所でも{room:,}台。"}
    return {
        "組合せ": f"合計の能力は足ります。営業所が使えるハブが{data.links}か所までなので、"
        "荷物をうまく振り分けられません。"
    }


def diagnose(data, limit_s=10):
    """条件を一つずつ緩め、すべて運べる最小の量を求める。

    Parameters
    ----------
    data : Data
        運び方が作れないと確かめた入力。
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
