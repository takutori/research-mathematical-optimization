"""要望を守る発注のしかたがないときの、原因と最小の対応量を調べる。"""

from dataclasses import dataclass

from .solver import HORIZON, RELAX, WEEK, solve

UNITS = dict(zip(RELAX, ("ケース", "ケース", "回/週", "ポイント"), strict=True))


@dataclass(frozen=True)
class Report:
    """診断の結果。causes は原因の説明の一覧。needs は対応から、緩める最小の量への対応で、
    その対応だけでは解決しないとき None。品切れの量は、割合（ポイント）で表す。"""

    causes: list
    needs: dict

    def message(self):
        """担当者に返す文を作る。"""
        lines = ["要望をすべて守る発注のしかたはありません。"]
        lines += [f"原因: {text}" for text in self.causes]
        works = {name: need for name, need in self.needs.items() if need is not None}
        if works:
            lines.append("次のどれか一つの対応で、計画が立ちます。")
        for name, need in works.items():
            size = f"{need:.0f}" if name == RELAX[2] else f"{need:.1f}"
            lines.append(f"・{name}: {size}{UNITS[name]}")
        others = [name for name, need in self.needs.items() if need is None]
        if others:
            lines.append(f"それだけでは解決しないもの: {'、'.join(others)}")
        return "\n".join(lines)


def causes(futures, s):
    """数えるだけで分かる原因を探す。

    Parameters
    ----------
    futures : list of Scenario
        シナリオ。
    s : Settings
        条件。

    Returns
    -------
    list of str
        原因の説明。
    """
    weekly = sum(sum(f.demand) for f in futures) / len(futures) * WEEK / HORIZON
    found = []
    if s.max_days * s.truck < weekly:
        found.append(
            f"需要は週に平均{weekly:.0f}ケース。{s.truck}ケースずつ週{s.max_days}回では足りません。"
        )
    if s.max_days and s.freezer + weekly / WEEK < weekly / s.max_days:
        found.append(
            f"週{s.max_days}回の納品では、1回に平均{weekly / s.max_days:.0f}ケース要りますが、"
            f"冷凍庫は{s.freezer}ケースまでです。"
        )
    return found or [
        "一つの条件では説明できません。需要の多い週や、仕入れが止まる日に足りなくなります。"
    ]


def diagnose(futures, s, lags=1):
    """条件を一つずつ緩め、計画が立つ最小の量を求める。

    Parameters
    ----------
    futures : list of Scenario
        計画が立たないと確かめたシナリオ。
    s : Settings
        条件。
    lags : int
        さかのぼる日数。

    Returns
    -------
    Report
        原因と対応。
    """
    needs = {}
    for name in RELAX:
        found = solve(futures, s, lags, relax=name)
        scale = 100 if name == RELAX[3] else 1
        needs[name] = found.extra * scale if found.status == "最適" else None
    return Report(causes(futures, s), needs)
