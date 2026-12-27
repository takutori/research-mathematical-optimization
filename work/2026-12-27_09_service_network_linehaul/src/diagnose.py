"""計画が立たないときに、原因と、対応ごとの最小の量を求める。"""

from dataclasses import dataclass, replace

from .solver import RELAX, reachable, solve


@dataclass(frozen=True)
class Diagnosis:
    """計画が立たない原因と対応。

    unreachable は、積み替えの回数の上限では届かない荷物。least_trucks は、積み替えの能力の
    上限を外したときに要る台数の最小値で、確定しなければ None。limit は台数の上限。
    blocked は、経路はあるのに、台数をいくら増やしても能力の上限で計画が立たないなら True。
    need は対応の名前から求解の結果への対応。
    """

    unreachable: list
    least_trucks: int | None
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
        lines = ["すべての荷物を今夜運ぶ計画はありません。"]
        if self.unreachable:
            names = "、".join(f"{o}→{d}" for o, d in self.unreachable)
            lines.append(f"原因: 積み替えの回数の上限では届かない荷物があります（{names}）。")
        if self.least_trucks is not None and self.least_trucks > self.limit:
            lines.append(
                f"原因: 積み替えの能力に上限がなくても、トラックが{self.least_trucks}台要ります。"
                f"使えるのは{self.limit}台です。"
            )
        if self.blocked:
            lines.append("原因: トラックをいくら増やしても、積み替えの能力を超えます。")
        if len(lines) == 1:
            lines.append("原因: トラックの台数と積み替えの能力の組合せです。")
        lines.append("次のどれか一つの対応で計画が立ちます。")
        for name, found in self.need.items():
            if found.extra:
                parts = sorted(found.extra.items(), key=lambda item: -item[1])
                spots = "、".join(f"{k} {v}" for k, v in parts[:4])
                note = "" if found.status == "最適" else "。最小とは確定していない"
                rest = f" ほか{len(parts) - 4}件" if len(parts) > 4 else ""
                lines.append(f"・{name}: 合計{sum(found.extra.values())}（{spots}{rest}）{note}")
        for status, text in (("実行不能", "それだけでは解決しない"), ("打切り", "時間内に確定しない")):
            names = [n for n, f in self.need.items() if f.status == status and not f.extra]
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
    pairs = reachable(data)
    lost = [k for k, boxes in data.demand.items() if boxes and k not in pairs]
    free = replace(data, capacity=dict.fromkeys(data.capacity, sum(data.demand.values())))
    found = solve(free, RELAX[0], time_limit_s=time_limit_s)
    least = data.trucks + sum(found.extra.values()) if found.status == "最適" else None
    need = {name: solve(data, name, time_limit_s=time_limit_s) for name in RELAX}
    blocked = not lost and need[RELAX[0]].status == "実行不能"
    return Diagnosis(lost, least, data.trucks, blocked, need)
