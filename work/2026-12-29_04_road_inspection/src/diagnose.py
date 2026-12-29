"""点検しきれないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, causes_of, read_data, solve


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因の文。needs は対応の名前から求解の結果への対応で、
    状態が実行不能なら、その対応だけでは点検しきれない。
    """

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = ["指定の道を点検しきれません。", "原因："]
        lines += [f"- {c}" for c in self.causes]
        lines.append("次のどちらかで計画が立ちます。")
        for name, found in self.needs.items():
            text = {"実行不能": "この対応だけでは解決しない", "未確定": "時間内に決まらない"}
            lines.append(f"- {name}：{text.get(found.status) or self.details[name]}")
        return "\n".join(lines)


def diagnose(data, limit_s=30):
    """原因を調べ、対応ごとに必要な最小の量を求める。

    Parameters
    ----------
    data : Data
        実行不能と分かった入力。
    limit_s : float
        対応一つあたりの制限時間（秒）。

    Returns
    -------
    Report
        原因と、対応ごとの結果。
    """
    needs = {name: solve(data, relax=name, limit_s=limit_s) for name in RELAX}
    causes, details = causes_of(data), {}
    longer, later = needs["時間を延ばす"], needs["別の日に回す"]
    if longer.status == "最適":
        causes.append(f"最短でも{longer.minutes:.1f}分かかり、上限の{data.limit:g}分を超える")
        details["時間を延ばす"] = f"{longer.amount:.1f}分"
    if later.status == "最適":
        left = [
            data.name(e) for e, r in enumerate(data.roads) if r.inspect and e not in later.inspected
        ]
        details["別の日に回す"] = f"{later.amount}本（例：{'、'.join(left)}）"
    return Report(tuple(causes), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
