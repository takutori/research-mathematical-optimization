"""計画が立たないときに、原因と、対応ごとの最小の量を求める。"""

from dataclasses import dataclass, replace

from .rule import cheapest_path
from .solver import RELAX, solve


@dataclass(frozen=True)
class Diagnosis:
    """計画が立たない原因と対応。

    unreachable は、行ける経路のない荷物。least_trips は、着車の上限を外したときに要る便数の
    最小値で、確定しなければ None。limit は便の上限。blocked は、経路はあるのに、便を
    いくら増やしても着車の上限で計画が立たないなら True。
    need は対応の名前から求解の結果への対応。
    """

    unreachable: list
    least_trips: int | None
    limit: int
    blocked: bool
    need: dict

    def message(self):
        """利用者に返す文を作る。

        Returns
        -------
        str
            原因と、選べる対応。
        """
        lines = ["すべての荷物を届ける計画はありません。"]
        if self.unreachable:
            names = "、".join(f"{p}→{w}" for p, w in self.unreachable)
            lines.append(f"原因: 使える区間では届かない荷物があります（{names}）。")
        if self.least_trips is not None and self.least_trips > self.limit:
            lines.append(
                f"原因: 着車の上限がなくても、便が{self.least_trips}便要ります。"
                f"使えるのは{self.limit}便です。"
            )
        if self.blocked:
            lines.append("原因: 便をいくら増やしても、倉庫の着車の上限を超えます。")
        if len(lines) == 1:
            lines.append("原因: 便の上限と着車の上限の組合せです。")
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
    # 荷物1種類が使う区間は、拠点の数より少ない。その分の便があれば、着車は制約にならない。
    plenty = sum(-(-b // data.size) for b in data.demand.values()) * (len(data.arrivals) + 1)
    free = replace(data, arrivals=dict.fromkeys(data.arrivals, plenty))
    found = solve(free, RELAX[0], time_limit_s=time_limit_s)
    least = data.trips + sum(found.extra.values()) if found.status == "最適" else None
    need = {name: solve(data, name, time_limit_s=time_limit_s) for name in RELAX}
    lost = [k for k, b in data.demand.items() if b and not cheapest_path(data, k)]
    blocked = not lost and need[RELAX[0]].status == "実行不能"
    return Diagnosis(lost, least, data.trips, blocked, need)
