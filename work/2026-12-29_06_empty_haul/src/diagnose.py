"""運びきれないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass

from .solver import loops_of, read_data, solve, times

RELAX = ("車を増やす", "外に頼む")


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因の文。needs は対応の名前から最小の量への対応で、None なら
    その対応だけでは運びきれない。details は利用者に見せる文。
    """

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = ["すべての便は運べません。", "原因："]
        lines += [f"- {c}" for c in self.causes]
        lines.append("次のどちらかで運べます。")
        lines += [
            f"- {name}：{self.details.get(name, 'この対応だけでは解決しない')}" for name in RELAX
        ]
        return "\n".join(lines)


def diagnose(data, limit_s=20):
    """1便だけでも1日で回れない便を探し、なければ台数の不足とする。対応の最小の量も求める。

    Parameters
    ----------
    data : Data
        運びきれないと分かった入力。
    limit_s : float
        求解一つあたりの制限時間（秒）。

    Returns
    -------
    Report
        原因と、対応ごとの最小の量（台、便）。
    """
    carried = {k for loop in loops_of(data) for k in loop.order}
    lost = [k for k, v in enumerate(data.loads) if v.count and k not in carried]
    needs, details, causes = dict.fromkeys(RELAX), {}, []
    for k in lost:
        v = data.loads[k]
        drive, duty = times(data, data.km[v.a][v.b] + data.km[v.b][v.a], 1)
        causes.append(
            f"{v.shipper}（{data.name(k)}）は、空で戻ると運転{drive / 60:.1f}時間、"
            f"拘束{duty / 60:.1f}時間で、どう組んでも1日で回れない"
        )
    if not lost:
        fewest = solve(data, "trucks", limit_s).trucks
        causes.append(f"どう組み合わせても{fewest}台要るのに、{data.trucks}台しかない")
        needs["車を増やす"] = fewest - data.trucks
        details["車を増やす"] = f"{fewest - data.trucks}台増やして{fewest}台"
    found = solve(data, "outside", limit_s)
    if found.status == "最適":
        needs["外に頼む"] = sum(found.outside.values())
        names = "、".join(
            f"{data.loads[k].shipper}（{data.name(k)}）{n}便" for k, n in found.outside.items()
        )
        details["外に頼む"] = f"{needs['外に頼む']}便（例：{names}）"
    return Report(tuple(causes), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
