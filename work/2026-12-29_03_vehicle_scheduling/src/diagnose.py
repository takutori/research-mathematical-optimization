"""全部の便を走らせられないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass, replace

from .solver import KINDS, RELAX, apart, read_data, solve


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因の文。needs は対応の名前から必要な最小の量への対応。None はその対応だけでは
    走らせられないこと、「未確定」は時間内に決まらないことを表す。details は量を説明する文。
    """

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = ["全部の便は走らせられません。", "原因：", *(f"- {c}" for c in self.causes)]
        lines.append("次のどれか一つで走らせられます。")
        for name, need in self.needs.items():
            text = {None: "この対応だけでは足りない", "未確定": "時間内に決まらない"}
            lines.append(f"- {name}：{text.get(need) or self.details[name]}")
        return "\n".join(lines)


def causes_of(data):
    """大型が要る便、全部の便の順に、どの2つも同じバスではできない便の数を、台数と比べる。

    Returns
    -------
    tuple of str
        原因の文。
    """
    found = []
    large = [i for i in data.ids if data.trips[i].large]
    checks = (("大型が要る便", large, data.fleet[0]), ("便", list(data.ids), sum(data.fleet)))
    for label, ids, limit in checks:
        if ids and len(proof := apart(data, ids)) > limit:
            names = "、".join(data.trips[i].name for i in proof)
            found.append(
                f"どの2つも同じバスではできない{label}が{len(proof)}本ある（{names}）。"
                f"使えるのは{limit}台"
            )
    return tuple(found or ["大型と中型の、それぞれの台数の組み合わせが合わない"])


def least_cut(data, limit_s=10):
    """準備の時間を何分縮めれば走らせられるか。0分にしても足りなければ None。

    縮めるほど続けてできる組は増えるだけなので、二分探索でよい。
    """

    def status(minutes):
        return solve(replace(data, ready=data.ready - minutes), limit_s=limit_s).status

    if (last := status(data.ready)) != "最適":
        return None if last == "実行不能" else "未確定"
    low, high = 0, data.ready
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
        if name == RELAX[1]:
            names = "、".join(data.trips[i].name for i in found.refused)
            details[name] = f"{found.amount}本（例：{names}）"
            continue
        more = [
            f"{kind}{count}台"
            for h, kind in enumerate(KINDS)
            if (count := sum(b.kind == h for b in found.buses) - data.fleet[h]) > 0
        ]
        details[name] = f"合わせて{found.amount}台（例：{'、'.join(more)}）"
    needs[RELAX[2]] = cut = least_cut(data, limit_s)
    details[RELAX[2]] = f"{cut}分短く"
    return Report(causes_of(data), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
