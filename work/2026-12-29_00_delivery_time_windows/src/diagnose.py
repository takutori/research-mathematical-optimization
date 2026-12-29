"""全部の店に納品できないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass, replace

import gurobipy as gp
from gurobipy import GRB

from .solver import RELAX, clock, list_routes, read_data, solve

DELAY = "約束を遅らせてもらう"
DELAY_MAX = 240


@dataclass(frozen=True)
class Report:
    """診断の結果。

    causes は原因の文。needs は対応の名前から必要な最小の量への対応。None はその対応だけでは
    納品できないこと、「未確定」は決まらなかったことを表す。details は量を説明する文。
    """

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = ["全部の店には納品できません。", "原因：", *(f"- {c}" for c in self.causes)]
        lines.append("次のどれか一つで納品できます。")
        for name, need in self.needs.items():
            text = {None: "この対応だけでは納品できない", "未確定": "決まらない"}
            lines.append(f"- {name}：{text.get(need) or self.details[name]}")
        return "\n".join(lines)


def later(data, minutes):
    """全部の店の、荷降ろしを始めてよい最も遅い時刻を、minutes 分遅くする。"""
    return replace(data, stores=tuple(replace(s, late=s.late + minutes) for s in data.stores))


def trucks_needed(data):
    """時刻を無視して、積載量と店の数の上限だけから、必要な最小の台数を求める（箱詰め問題）。

    Returns
    -------
    int or None
        台数。1店の需要が積載量を超えるときは None。
    """
    if any(s.demand > data.capacity for s in data.stores):
        return None
    size, count = len(data.stores), len(data.stores)
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.Threads, m.Params.Seed = 4, 1
        y = m.addVars(size, count, vtype=GRB.BINARY)
        use = m.addVars(count, vtype=GRB.BINARY)
        m.addConstrs(y.sum(i, "*") == 1 for i in range(size))
        for k in range(count):
            load = gp.quicksum(s.demand * y[i, k] for i, s in enumerate(data.stores))
            m.addConstr(load <= data.capacity * use[k])
            m.addConstr(y.sum("*", k) <= data.max_stops * use[k])
        m.addConstrs(use[k] >= use[k + 1] for k in range(count - 1))
        m.setObjective(use.sum())
        m.optimize()
        return round(m.ObjVal)


def causes_of(data):
    """単独の店、需要の合計、箱詰め、時刻の順に原因を探す。

    Returns
    -------
    tuple of str
        原因の文。
    """
    found, trucks = [], sum(d.trucks for d in data.depots)
    alone = {i for v in list_routes(replace(data, max_stops=1)) for i in v.order}
    for i in data.store_ids:
        s = data.store(i)
        if s.demand > data.capacity:
            found.append(f"{s.name}の需要{s.demand}台は、積載量{data.capacity}台を超える")
        elif i not in alone:
            first = min(data.start + data.travel[d][i] for d in range(len(data.depots)))
            if first > s.late:
                found.append(f"{s.name}は、直行しても{clock(first)}で、約束に遅れる")
            else:
                found.append(f"{s.name}だけを回っても、勤務時間か営業時間に収まらない")
    total = sum(s.demand for s in data.stores)
    if total > trucks * data.capacity:
        found.append(f"需要の合計{total}台は、{trucks}台で運べる{trucks * data.capacity}台を超える")
    if found:
        return tuple(found)
    need = trucks_needed(data)
    if need > trucks:
        return (f"合計は足りるが、積み合わせが悪く、時刻を無視しても{need}台要る",)
    return ("積む量だけなら足りるが、時間帯か勤務時間のために、1台で回れる店が限られる",)


def least_delay(data):
    """全部の店の約束を同じ分だけ遅らせるとき、納品できるようになる最小の分を二分探索で求める。

    遅らせるほど、回れるルートは増えるだけなので、一度納品できれば、それより大きい値でも
    納品できる。
    """

    def possible(minutes):
        return solve(later(data, minutes)).status == "最適"

    if not possible(DELAY_MAX):
        return None
    low, high = 0, DELAY_MAX
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if possible(middle) else (middle, high)
    return high


def diagnose(data):
    """対応ごとに、必要な最小の量を求める。

    Parameters
    ----------
    data : Data
        実行不能と分かった入力。

    Returns
    -------
    Report
        原因と、対応ごとの結果。
    """
    needs, details = {}, {}
    for name in RELAX:
        try:
            found = solve(data, relax=name)
        except ValueError:
            needs[name] = "未確定"
            continue
        needs[name] = {"最適": found.amount, "未確定": "未確定"}.get(found.status)
        if name == RELAX[0]:
            details[name] = f"{found.amount}台"
        else:
            left = "、".join(data.name(i) for i in found.dropped)
            details[name] = f"{found.amount}店（例：{left}）"
    try:
        needs[DELAY] = least_delay(data)
    except ValueError:
        needs[DELAY] = "未確定"
    details[DELAY] = f"全部の店で{needs[DELAY]}分"
    return Report(causes_of(data), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
