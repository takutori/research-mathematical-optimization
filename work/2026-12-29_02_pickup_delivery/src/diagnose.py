"""全部の荷物を運べないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass, replace

from .solver import RELAX, clock, read_data, solve

MAX_DELAY = 240


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因の文。needs は対応の名前から必要な最小の量への対応。None はその対応だけでは
    運べないこと、「未確定」は時間内に決まらないことを表す。details は量を説明する文。
    """

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = ["全部の荷物は運べません。", "原因：", *(f"- {c}" for c in self.causes)]
        lines.append("次のどれか一つで運べます。")
        for name, need in self.needs.items():
            text = {None: "この対応だけでは運べない", "未確定": "時間内に決まらない"}
            lines.append(f"- {name}：{text.get(need) or self.details[name]}")
        return "\n".join(lines)


def later(data, minutes):
    """全部の荷物の納期を、同じ分数だけ遅らせる。"""
    return replace(data, jobs=tuple(replace(j, due=j.due + minutes) for j in data.jobs))


def alone(data, job):
    """1つの荷物だけを直行で運んでも守れない条件を、文で返す。なければ None。"""
    if job.load > data.capacity:
        return f"{job.name}の{job.load}枚は、積載量の{data.capacity}枚を超える"
    begin = max(data.start + data.travel[0][job.origin], job.ready)
    reach = begin + job.minutes + data.travel[job.origin][job.dest]
    if reach > job.due:
        return f"{job.name}は、直行しても着くのが{clock(reach)}で、納期の{clock(job.due)}に遅れる"
    if reach + job.minutes + data.travel[job.dest][0] > data.end:
        return f"{job.name}だけを運んでも、車庫を閉める{clock(data.end)}に戻れない"
    return None


def causes_of(data, limit_s=10):
    """荷物1つずつ、荷物の数、積載量と納期の順に原因を探す。

    Returns
    -------
    tuple of str
        原因の文。
    """
    if found := [text for j in data.jobs if (text := alone(data, j))]:
        return tuple(found)
    need = -(-len(data.jobs) // data.max_jobs)
    if need > data.trucks:
        text = f"荷物{len(data.jobs)}個は、1台に{data.max_jobs}個までなので{need}台要るが、"
        return (text + f"{data.trucks}台しかない",)
    # 条件を一つだけ外して運べるようになれば、その条件が台数不足の原因である。
    room = replace(data, capacity=sum(j.load for j in data.jobs))
    free = later(data, data.end)
    for text, changed in (
        ("積載量がもっと大きければ運べる。同時に積めない荷物が重なっている", room),
        ("納期がなければ運べる。急ぐ時間帯が重なっている", free),
    ):
        if solve(changed, limit_s=limit_s).status == "最適":
            found.append(text)
    text = "積載量だけ、納期だけを緩めても運べない。車庫の時間に対して、荷物が多すぎる"
    return tuple(found or [text])


def least_delay(data, limit_s=10):
    """全部の荷物の納期を同じだけ遅らせるとき、運べるようになる最小の分数。

    遅らせるほど回れるルートは増えるだけなので、二分探索でよい。
    """

    def status(minutes):
        return solve(later(data, minutes), limit_s=limit_s).status

    if (last := status(MAX_DELAY)) != "最適":
        return None if last == "実行不能" else "未確定"
    low, high = 0, MAX_DELAY
    while high - low > 1:
        middle = (low + high) // 2
        now = status(middle)
        if now == "未確定":
            return "未確定"
        low, high = (low, middle) if now == "最適" else (middle, high)
    return high


def diagnose(data, limit_s=10):
    """対応ごとに、必要な最小の量を求める。

    Parameters
    ----------
    data : Data
        実行不能と分かった入力。
    limit_s : float
        計算1回の制限時間（秒）。

    Returns
    -------
    Report
        原因と、対応ごとの結果。
    """
    needs, details = {}, {}
    for name in RELAX[:2]:
        found = solve(data, relax=name, limit_s=limit_s)
        needs[name] = "未確定" if found.status == "未確定" else found.amount
        if name == RELAX[0]:
            details[name] = f"{found.amount}台"
        else:
            names = "、".join(data.jobs[k - 1].name for k in found.skipped)
            details[name] = f"{found.amount}個（例：{names}）"
    needs[RELAX[2]] = delay = least_delay(data, limit_s)
    details[RELAX[2]] = f"どの荷物も{delay}分"
    return Report(causes_of(data, limit_s), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
