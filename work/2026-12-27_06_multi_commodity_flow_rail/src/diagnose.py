"""計画が立たないときに、原因と、対応ごとの最小の量を求める。"""

from dataclasses import dataclass

from .solver import RELAX, audit, solve

UNIT = {"鉄道の枠を増やす": "両", "トラックを増やす": "台", "出荷を見送る": "個"}


@dataclass(frozen=True)
class Diagnosis:
    """計画が立たない原因と対応。

    trucks_needed は、鉄道を最大限に使っても必要なトラックの最小台数。確定できなければ
    None。full は、その計画で空きが12ft1個分に満たない区間。need は対応の名前から
    求解の結果への対応。
    """

    trucks_limit: int
    trucks_needed: int | None
    full: tuple
    need: dict

    def message(self):
        """利用者に返す文を作る。

        Returns
        -------
        str
            原因と、選べる対応。
        """
        lines = ["すべての荷物を届ける計画はありません。"]
        if self.trucks_needed is not None:
            lines.append(
                f"原因: 鉄道を最大限に使っても、トラックが{self.trucks_needed}台要ります。"
                f"使えるのは{self.trucks_limit}台です。"
            )
        if self.full:
            lines.append(f"空きのない区間: {'、'.join('→'.join(a) for a in self.full)}")
        lines.append("次のどれか一つの対応で計画が立ちます。")
        for name, found in self.need.items():
            if found.status == "最適":
                spots = "、".join(
                    f"{'→'.join(k) if isinstance(k, tuple) else k} {v}"
                    for k, v in found.extra.items()
                )
                total = sum(found.extra.values())
                lines.append(f"・{name}: {total}{UNIT[name]}（{spots}）")
        for status, text in (("実行不能", "それだけでは解決しない"), ("打切り", "時間内に確定しない")):
            names = [n for n, f in self.need.items() if f.status == status]
            if names:
                lines.append(f"{text}もの: {'、'.join(names)}")
        return "\n".join(lines)


def diagnose(data, time_limit_s=20):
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
    more, full, trucks = need["トラックを増やす"], (), None
    if more.status == "最適":
        trucks = data.trucks + sum(more.extra.values())
        used, small = audit(data, more.rail, more.truck)["used"], min(data.slots.values())
        full = tuple(a for a, (_, slots) in data.rail.items() if slots - used[a] < small)
    return Diagnosis(data.trucks, trucks, full, need)
