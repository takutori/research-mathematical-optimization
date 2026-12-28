"""必須の客先を回りきれないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, clock, fastest, read_data, solve, timeline


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因の文。needs は対応の名前から求解の結果への対応で、
    状態が実行不能なら、その対応だけでは回れない。
    """

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = [
            "必須の客先を回りきれません。",
            "原因：",
            *(f"- {c}" for c in self.causes),
        ]
        lines.append("次のどれか一つで回れます。")
        for name, found in self.needs.items():
            text = {
                "実行不能": "この対応だけでは回れない",
                "未確定": "時間内に決まらない",
            }
            lines.append(f"- {name}：{text.get(found.status) or self.details[name]}")
        return "\n".join(lines)


def causes_of(data):
    """必須の客先だけを見て、単独・2件・全体の順に原因を探す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of str
        原因の文。
    """
    must, near = [i for i, v in enumerate(data.customers, 1) if v.must], fastest(data.travel)
    first = {i: max(data.start + near[0][i], data.customers[i - 1].early) for i in must}
    alone = [i for i in must if first[i] > data.customers[i - 1].late]
    found = [f"{data.name(i)}は、最初に行っても{clock(first[i])}で、約束に遅れる" for i in alone]
    late_back = [
        i for i in must if i not in alone and first[i] + data.work(i) + near[i][0] > data.end
    ]
    found += [f"{data.name(i)}だけでも、終業までに戻れない" for i in late_back]

    def follows(i, j):
        return first[i] + data.work(i) + near[i][j] <= data.customers[j - 1].late

    for k, i in enumerate(must):
        for j in must[k + 1 :]:
            if i not in alone and j not in alone and not follows(i, j) and not follows(j, i):
                found.append(f"{data.name(i)}と{data.name(j)}は、どちらを先にしても間に合わない")
    work = sum(data.work(i) for i in must) + data.lunch_minutes
    if work > data.end - data.start:
        found.append(f"必須の作業と昼休みだけで{work}分あり、勤務時間を超える")
    return tuple(found or ["1件や2件ずつなら回れるが、移動、約束、昼休みを合わせると回れない"])


def diagnose(data, limit_s=10):
    """対応ごとに、必要な最小の量を求める。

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
    needs, details = {}, {}
    for name in RELAX:
        found = needs[name] = solve(data, relax=name, limit_s=limit_s)
        if found.status != "最適":
            continue
        if name == "残業する":
            details[name] = f"{found.amount:.0f}分"
        elif name == "必須を別の日に回す":
            left = [
                v.name for i, v in enumerate(data.customers, 1) if v.must and i not in found.order
            ]
            details[name] = f"{found.amount:.0f}件（例：{'、'.join(left)}）"
        else:
            problems = timeline(data, found.order, found.lunch)[2]
            details[name] = f"合計{found.amount:.0f}分（{'、'.join(problems)}）"
    return Report(causes_of(data), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
