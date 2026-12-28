"""配置が一つも作れないときの、原因と最小の対応量を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, solve

UNITS = dict(zip(RELAX, ("台", "区画", "組", "台"), strict=True))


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
        lines = ["要望をすべて守る配置はありません。"]
        lines += [f"原因: {text}" for text in self.causes.values()]
        works = {k: v for k, v in self.needs.items() if v and v != "未確定"}
        if works:
            lines.append("次のどれか一つの対応で、配置が作れます。")
        for name, (amount, detail) in works.items():
            where = "" if name == RELAX[0] else f"（例：{'、'.join(n for n, _ in detail)}）"
            lines.append(f"・{name}: {amount}{UNITS[name]}{where}")
        for state, text in ((None, "それだけでは解決しないもの"), ("未確定", "時間内に分からないもの")):
            names = [k for k, v in self.needs.items() if v == state]
            if names:
                lines.append(f"{text}: {'、'.join(names)}")
        return "\n".join(lines)


def causes(data, moves):
    """数えるだけで言い切れる原因を探す。

    Parameters
    ----------
    data : Data
        入力。
    moves : tuple or None or str
        「動かす台数を増やす」の結果。

    Returns
    -------
    dict
        原因の名前から説明への対応。
    """
    found = {}
    usable = [k for k, z in data.zones.items() if z.usable]
    strong = [k for k in usable if data.zones[k].strong]
    heavy = [i for i, it in data.machines.items() if it.heavy]
    if len(data.machines) > len(usable):
        found["区画"] = f"設備が{len(data.machines)}台あり、使える区画は{len(usable)}。"
    if len(heavy) > len(strong):
        found["床"] = f"強い床の要る設備が{len(heavy)}台あり、床の強い区画は{len(strong)}。"
    stuck = [i for i, it in data.machines.items() if it.fixed and not data.allowed(i)]
    if stuck:
        found["固定"] = f"動かせない{'、'.join(stuck)}が、今の区画に置けません。"
    if not found and isinstance(moves, tuple):
        total = data.max_moves + moves[0]
        found["台数"] = f"要望を守るには最低{total}台動かします。上限は{data.max_moves}台。"
    return found or {"組合せ": "一つの条件では説明できず、条件の組合せで置けなくなっています。"}


def diagnose(data, time_limit_s=10):
    """条件を一つずつ緩め、配置が作れる最小の量を求める。

    Parameters
    ----------
    data : Data
        配置が作れないと確かめた入力。
    time_limit_s : float
        対応一つあたりの制限時間（秒）。

    Returns
    -------
    Report
        原因と対応。
    """
    needs = {}
    for name in RELAX:
        found = solve(data, relax=name, time_limit_s=time_limit_s)
        if found.status == "最適":
            needs[name] = (sum(v for _, v in found.extra), found.extra)
        else:
            needs[name] = None if found.status == "実行不能" else "未確定"
    return Report(causes(data, needs[RELAX[0]]), needs)
