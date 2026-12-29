"""荷物を積み切れないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass, replace

from .solver import KINDS, Result, amount_text, fits, read_data, solve, total

MOST_EXTRA = 3


@dataclass(frozen=True)
class Report:
    """診断の結果。

    status は 積み切れる・積み切れない・未確定。extra は車種ごとの、追加で要る台数。
    MOST_EXTRA 台でも足りなければ None、時間内に決まらなければ 未確定。
    later は、積み残しを最小にした載せ方。
    """

    status: str
    causes: tuple
    extra: dict
    later: Result | None
    left: tuple = ()

    def message(self):
        """利用者に見せる文にする。"""
        if self.status != "積み切れない":
            return {"積み切れる": "全部を積めます。"}.get(self.status, "時間内に決まりません。")
        lines = ["今日の車では、荷物を積み切れません。", "原因："]
        lines += [f"- {c}" for c in self.causes]
        lines.append("次のどれか一つで対応できます。")
        for name, need in self.extra.items():
            text = f"{need}台" if isinstance(need, int) else need
            lines.append(f"- {name}を追加で頼む：{text or f'{MOST_EXTRA}台でも足りない'}")
        if self.later.status == "最適":
            names = "、".join(self.left)
            lines.append(
                f"- 荷物を翌日に回す：{len(self.left)}件（例：{names}）。"
                f"残りの費用は{self.later.cost:,}円"
            )
        return "\n".join(lines)


def causes_of(data):
    """荷物1つずつ、種類ごとの合計、組合せの順に原因を探す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of str
        原因の文。
    """
    fleet, found = data.fleet(), []
    for i, item in enumerate(data.items):
        if not any(fits(data, v, (i,)) for v in fleet):
            found.append(f"{item.name}は、1つだけでも、どの車にも載らない")
    need = total(data, range(len(data.items)))
    have = tuple(sum(data.limit(v)[k] for v in fleet) for k in range(len(KINDS)))
    for k, name in enumerate(KINDS):
        if need[k] > have[k]:
            found.append(
                f"{name}の合計が{amount_text(k, need[k])}で、"
                f"全部の車の上限{amount_text(k, have[k])}を超える"
            )
    return tuple(found or ["種類ごとの合計は足りるが、うまく分ける組合せがない"])


def extra_vehicles(data, name, limit_s=10):
    """車種 name だけを増やすとき、全部を積むのに要る最小の台数を求める。

    Parameters
    ----------
    data : Data
        積み切れない入力。
    name : str
        増やす車種。
    limit_s : float
        制限時間（秒）。

    Returns
    -------
    int or str or None
        台数。MOST_EXTRA 台でも足りなければ None、時間内に決まらなければ 未確定。
    """
    chosen = next(v for v in data.vehicles if v.name == name)
    vehicles = [replace(v, cost=0) for v in data.vehicles]
    vehicles.append(replace(chosen, name=f"追加の{name}", cost=1, count=MOST_EXTRA))
    found = solve(replace(data, vehicles=tuple(vehicles)), limit_s=limit_s)
    return {"最適": found.cost, "実行不能": None}.get(found.status, "未確定")


def diagnose(data, limit_s=10):
    """積み切れるかを判定し、積み切れなければ対応ごとの最小の量を求める。

    Parameters
    ----------
    data : Data
        入力。
    limit_s : float
        求解1回あたりの制限時間（秒）。

    Returns
    -------
    Report
        判定、原因、対応の量。
    """
    found = solve(data, limit_s=limit_s)
    if found.loads:
        return Report("積み切れる", (), {}, None)
    if found.status != "実行不能":
        return Report("未確定", (), {}, None)
    later = solve(data, leave=True, limit_s=limit_s)
    extra = {v.name: extra_vehicles(data, v.name, limit_s) for v in data.vehicles}
    left = tuple(data.items[i].name for i in later.left)
    return Report("積み切れない", causes_of(data), extra, later, left)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
