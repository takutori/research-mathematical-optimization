"""現行ルール。運搬量が一番減る1手を、減らなくなるまで繰り返す。"""

from .solver import audit


def current_rule(data):
    """設備を1台動かすか2台入れ替え、運搬量が一番減る手を選び続ける。

    悪くなる手は選ばない。要望を破る配置にもしない。今の配置がすでに要望を破っている
    ときは、破った要望の数が減る手を先に選ぶ。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict
        設備から区画への対応。
    """
    plan = data.current()

    def score(candidate):
        found = audit(data, candidate)
        return len(found["problems"]), found["value"]

    now = score(plan)
    while True:
        choices = []
        for i, k in plan.items():
            for m in data.zones:
                if m != k:
                    other = {j: k for j, place in plan.items() if place == m}
                    choices.append(plan | {i: m} | other)
        best = min(choices, key=score)
        if score(best) >= now:
            return plan
        plan, now = best, score(best)
