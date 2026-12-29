"""集めきれないときの、原因と必要な対応を調べる。

道路網がつながっていれば、集めきれるかどうかは、走る距離によらず、量の詰め込みだけで決まる。
"""

from dataclasses import dataclass

from .solver import fewest, pack, read_data

RELAX = ("車を増やす", "大きい車にする", "後日に回す")


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因の文。needs は対応の名前から最小の量への対応で、None なら
    その対応だけでは集めきれない。details は利用者に見せる文。
    """

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = ["ごみを集めきれません。", "原因："]
        lines += [f"- {c}" for c in self.causes]
        lines.append("次のどれか一つで集めきれます。")
        lines += [
            f"- {name}：{self.details.get(name, 'この対応だけでは解決しない')}" for name in RELAX
        ]
        return "\n".join(lines)


def causes_of(data):
    """単独の道、量の合計、組合せの順に原因を探す。"""
    big = [e for e in data.jobs if data.roads[e].kg > data.capacity]
    if big:
        return tuple(
            f"{data.name(e)}の{data.roads[e].kg}kgは、1台に積める{data.capacity}kgを超える"
            for e in big
        )
    total, room = sum(r.kg for r in data.roads), data.trucks * data.capacity
    if total > room:
        return (f"量の合計{total}kgが、{data.trucks}台に積める{room}kgを超える",)
    fits = f"量の合計{total}kgは{data.trucks}台の{room}kgに収まる"
    return (f"{fits}が、1本の道を分けずに積む組合せがない",)


def diagnose(data):
    """対応ごとに、必要な最小の量を求める。

    Parameters
    ----------
    data : Data
        集めきれないと分かった入力。

    Returns
    -------
    Report
        原因と、対応ごとの最小の量（台、kg、kg）。
    """
    needs, details = dict.fromkeys(RELAX), {}
    if all(data.roads[e].kg <= data.capacity for e in data.jobs):
        trucks = max(fewest(data), data.trucks)
        while pack(data, trucks)[0] != "最適":
            trucks += 1
        needs["車を増やす"] = trucks - data.trucks
        details["車を増やす"] = f"{trucks - data.trucks}台増やして{trucks}台"
    _, capacity, _ = pack(data, goal="capacity")
    needs["大きい車にする"] = capacity - data.capacity
    details["大きい車にする"] = (
        f"1台に積める量を{capacity}kgにする（{capacity - data.capacity}kg増）"
    )
    _, left, loads = pack(data, goal="leave")
    done = {e for load in loads for e in load}
    names = "、".join(data.name(e) for e in data.jobs if e not in done)
    needs["後日に回す"] = left
    details["後日に回す"] = f"{left}kg（例：{names}）"
    return Report(causes_of(data), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
