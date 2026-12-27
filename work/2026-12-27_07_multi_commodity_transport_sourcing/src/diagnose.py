"""計画が立たないときに、原因と、対応ごとの最小の量を求める。"""

from dataclasses import dataclass, replace

from .solver import RELAX, solve


@dataclass(frozen=True)
class Diagnosis:
    """計画が立たない原因と対応。

    small は、全部の需要を集めても最低ロットに届かない製品から (需要, 最低ロット) への対応。
    time_short は、最低ロットをなくしても時間が足りないなら True、足りるなら False、
    時間内に確かめられなければ None。need は対応の名前から求解の結果への対応。
    """

    small: dict
    time_short: bool | None
    need: dict

    def message(self):
        """利用者に返す文を作る。

        Returns
        -------
        str
            原因と、選べる対応。
        """
        lines = ["すべての条件を守る計画はありません。"]
        for k, (total, least) in self.small.items():
            lines.append(f"原因: {k}の需要は合計{total}枚で、最低ロットの{least}枚に届きません。")
        if self.time_short:
            lines.append("原因: 最低ロットをなくしても、工場の時間が足りません。")
        elif self.time_short is False and not self.small:
            lines.append("原因: 最低ロットと工場の時間の組合せです。どちらか一方だけなら守れます。")
        lines.append("次のどれか一つの対応で計画が立ちます。")
        for name, found in self.need.items():
            if found.status == "最適":
                parts = sorted(found.extra.items(), key=lambda item: -item[1])
                spots = "、".join(f"{k} {v}" for k, v in parts[:4])
                rest = f" ほか{len(parts) - 4}件" if len(parts) > 4 else ""
                lines.append(f"・{name}: 合計{sum(found.extra.values())}（{spots}{rest}）")
        for status, text in (("実行不能", "それだけでは解決しない"), ("打切り", "時間内に確定しない")):
            names = [n for n, f in self.need.items() if f.status == status]
            if names:
                lines.append(f"{text}もの: {'、'.join(names)}")
        return "\n".join(lines)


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
    small = {}
    for k in data.products:
        total = sum(d for (_, q), d in data.demand.items() if q == k)
        least = min((line[3] for (_, q), line in data.lines.items() if q == k), default=0)
        if 0 < total < least:
            small[k] = (total, least)
    free = replace(data, lines={key: (*line[:3], 0) for key, line in data.lines.items()})
    found = solve(free, time_limit_s=time_limit_s)
    short = True if found.status == "実行不能" else False if found.ship else None
    need = {name: solve(data, name, time_limit_s=time_limit_s) for name in RELAX}
    return Diagnosis(small, short, need)
