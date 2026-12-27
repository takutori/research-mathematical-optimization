"""枠の数が減らせない理由と、計画が立たないときの原因・対応を求める。"""

import math
from dataclasses import dataclass

from .solver import RELAX, slot_name, solve

UNITS = dict(zip(RELAX, ("枠", "台", "個", "枠", "件"), strict=True))


@dataclass(frozen=True)
class Diagnosis:
    """計画が立たない原因と対応。

    causes は原因を述べた文の並び。need は対応の名前から求解の結果への対応。
    """

    causes: list
    need: dict

    def message(self):
        """利用者に返す文を作る。

        Returns
        -------
        str
            原因と、選べる対応。
        """
        lines = ["すべての注文を納期までに作る計画はありません。"]
        lines += [f"原因: {text}" for text in self.causes]
        if not self.causes:
            lines.append("原因: 一つの条件だけではなく、治具・機械・加工の種類・納期の組合せです。")
        lines.append("次のどれか一つの対応で計画が立ちます。")
        for name, found in self.need.items():
            if found.extra:
                parts = sorted(found.extra.items(), key=lambda item: -item[1])
                spots = "、".join(f"{k} {v}" for k, v in parts[:4])
                rest = f" ほか{len(parts) - 4}件" if len(parts) > 4 else ""
                note = "" if found.status == "最適" else "。最小とは確定していない"
                total = f"合計{sum(found.extra.values())}{UNITS[name]}"
                lines.append(f"・{name}: {total}（{spots}{rest}）{note}")
        for status, text in (("実行不能", "それだけでは解決しない"), ("打切り", "時間内に確定しない")):
            names = [n for n, f in self.need.items() if f.status == status and not f.extra]
            if names:
                lines.append(f"{text}もの: {'、'.join(names)}")
        return "\n".join(lines)


def bounds(data, last=None):
    """ある枠までに仕上げる注文だけを見て、必要な枠の数の下限を求める。

    Parameters
    ----------
    data : Data
        入力。
    last : int, optional
        納期がこの枠までの注文だけを見る。省くと、すべての注文を見る。

    Returns
    -------
    dict of str to float
        理由を述べた文から、必要な枠の数への対応。治具が1個もなければ無限大。
    """
    group = [i for i in data.orders if last is None or data.due(i) <= last]
    found = {}
    if group:
        found[f"注文が{len(group)}件あり、機械は{data.machines}台"] = math.ceil(
            len(group) / data.machines
        )
    for jig, copies in data.jigs.items():
        users = [i for i in data.users(jig) if i in group]
        if users:
            need = math.ceil(len(users) / copies) if copies else math.inf
            found[f"治具{jig}を使う注文が{len(users)}件あり、治具は{copies}個"] = need
    return found


def causes(data):
    """枠が足りないと、数えるだけで分かる原因を返す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    list of str
        原因。空でも、計画が立つとは限らない。
    """
    lines, seen = [], set()
    for last in sorted({data.due(i) for i in data.orders}):
        for text, need in bounds(data, last).items():
            subject = text.split("注文が")[0]
            if last < need < math.inf and subject not in seen:
                seen.add(subject)
                until = f"{slot_name(data, last)}まで（{last}枠）に作る"
                lines.append(f"{until}{text}。{need}枠要ります。")
    empty = [text for text, need in bounds(data).items() if need == math.inf]
    return [f"{text}。何枠あっても足りません。" for text in empty] + lines


def diagnose(data, time_limit_s=10):
    """原因と、対応ごとの最小の量を求める。

    Parameters
    ----------
    data : Data
        計画が立たないと分かっている入力。
    time_limit_s : float
        1回の求解の制限時間（秒）。

    Returns
    -------
    Diagnosis
        原因と対応。
    """
    need = {name: solve(data, name, time_limit_s=time_limit_s) for name in RELAX}
    return Diagnosis(causes(data), need)
