"""全部の注文を運べないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, least_trucks, read_data, solve, visits_of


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
        lines = ["全部の注文は運べません。", "原因：", *(f"- {c}" for c in self.causes)]
        lines.append("次のどれか一つで運べます。")
        for name, need in self.needs.items():
            text = {None: "この対応だけでは運べない", "未確定": "時間内に決まらない"}
            lines.append(f"- {name}：{text.get(need) or self.details[name]}")
        return "\n".join(lines)


def causes_of(data):
    """1件ずつ、枚数の合計、積み合わせの順に原因を探す。

    Returns
    -------
    tuple of str
        原因の文。
    """
    found = []
    for c in data.customers:
        need = -(-c.demand // data.capacity)
        if c.demand < data.min_drop:
            found.append(f"{c.name}の{c.demand}枚は、1回に降ろす最低の{data.min_drop}枚より少ない")
        if need > c.max_visits:
            found.append(f"{c.name}の{c.demand}枚は{need}回要るが、荷受けは{c.max_visits}回まで")
    total, room = sum(c.demand for c in data.customers), data.trucks * data.capacity
    if total > room:
        need = least_trucks(data)
        found.append(
            f"合計{total}枚は、{data.trucks}台で運べる{room}枚を超える（{need}台以上要る）"
        )
    text = "合計は足りるが、分ける回数か、1台が回る件数の上限のために、うまく積み合わせられない"
    return tuple(found or [text])


def diagnose(data, limit_s=10):
    """対応ごとに、必要な最小の量を求める。

    Parameters
    ----------
    data : Data
        実行不能と分かった入力。
    limit_s : float
        対応一つあたりの、計算1回の制限時間（秒）。

    Returns
    -------
    Report
        原因と、対応ごとの結果。
    """
    needs, details = {}, {}
    for name in RELAX:
        found = solve(data, relax=name, limit_s=limit_s)
        # 量が最小と決まれば、その中で費用が最小と決まらなくても、必要な量は答えられる。
        needs[name] = found.amount if found.amount is not None else None
        if found.status == "未確定" and found.amount is None:
            needs[name] = "未確定"
        if found.amount is None:
            continue
        if name == RELAX[0]:
            details[name] = f"{found.amount}台"
        elif name == RELAX[1]:
            visits = visits_of(found.trucks)
            more = [
                f"{data.name(i)}を{visits[i]}回に"
                for i in data.ids
                if visits[i] > data.customers[i - 1].max_visits
            ]
            details[name] = f"合わせて{found.amount}回（例：{'、'.join(more)}）"
        else:
            left = [f"{data.name(i)}の{n}枚" for i, n in found.left.items()]
            details[name] = f"合わせて{found.amount}枚（例：{'、'.join(left)}）"
    return Report(causes_of(data), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
