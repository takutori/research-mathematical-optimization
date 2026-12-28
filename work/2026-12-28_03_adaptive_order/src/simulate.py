"""計画に使っていない期間で、毎日の発注を実際どおりに進めて確かめる。"""

import random
from dataclasses import dataclass, replace

import pandas as pd

from .solver import DAYS, LEVEL, WEEK, rounded, scenarios, solve, stop_path

# 今の発注のしかた。月・水・金に届けてもらう。
NOW_DAYS = (0, 2, 4)


@dataclass
class State:
    """ある日の朝の状態。stock は在庫（負なら待たせている量）、waiting は頼んだのに届いていない量。"""

    stock: float
    waiting: float
    past: list


class Adaptive:
    """毎週の初めに、直近1年の記録と今の在庫からルールを作り直す発注。"""

    def __init__(
        self, demand, settings, days, finish, lags=1, kind=LEVEL, count=52, make=scenarios
    ):
        """需要の記録、条件、納品の曜日、2週間後の在庫の下限、さかのぼる日数、ルールの種類、
        シナリオの数と作り方を受け取る。"""
        self.demand, self.settings, self.days, self.finish = demand, settings, days, finish
        self.lags, self.kind, self.count, self.make = lags, kind, count, make
        self.rule, self.failed = None, 0

    def order(self, week, k, state):
        """その日の、丸める前の発注量を返す。週の初めなら、先にルールを作り直す。"""
        if k == 0:
            futures = self.make(self.demand, week, self.settings, self.count)
            # 今の在庫のせいで不足の割合を守れない週は、その条件だけを外して計画する。
            for s in (self.settings, replace(self.settings, rate=1e6)):
                found = solve(
                    futures,
                    s,
                    self.lags,
                    self.kind,
                    state.stock,
                    state.waiting,
                    self.days,
                    self.finish,
                )
                if found.rule:
                    self.rule = found.rule
                    break
                self.failed += 1
        return self.rule.amount(k, state.past, state.stock + state.waiting)


class Current:
    """今の担当者のやり方。次の納品までの日数に1日を足した分まで、在庫を戻す。"""

    days = NOW_DAYS
    failed = 0

    def order(self, week, k, state):
        """その日の発注量を返す。1日の需要は、直近2週間の平均で見込む。"""
        if k not in self.days:
            return 0
        gap = next(n for n in range(1, WEEK + 1) if (k + n) % WEEK in self.days)
        mean = sum(state.past[: 2 * WEEK]) / len(state.past[: 2 * WEEK])
        return max(0, mean * (gap + 1) - state.stock - state.waiting)


def run(demand, s, policy, first, weeks, seed, start=100):
    """需要の記録に沿って、毎日の発注・納品・在庫を進める。

    Parameters
    ----------
    demand : sequence of int
        日ごとの需要。
    s : Settings
        費用と条件。
    policy : Adaptive or Current
        発注のしかた。
    first, weeks : int
        始める週の番号と、週の数。
    seed : int
        仕入れが止まる日を決める乱数の種。
    start : float
        初めの在庫（ケース）。

    Returns
    -------
    pandas.DataFrame
        1行が1日。発注、納品、需要、終わりの在庫と、待たせている量。
    """
    path = stop_path(weeks * WEEK, s, random.Random(seed))
    t0 = first * WEEK
    state = State(start, 0, list(reversed(demand[t0 - 2 * WEEK : t0])))
    rows = []
    for n in range(weeks * WEEK):
        week, k = first + n // WEEK, n % WEEK
        order = rounded(policy.order(week, k, state), s)
        waiting = state.waiting + order
        arrived = waiting if path[n] else 0
        need = demand[t0 + n]
        stock = state.stock + arrived - need
        rows.append(
            {
                "week": week,
                "weekday": DAYS[k],
                "open": path[n],
                "order": order,
                "arrived": arrived,
                "demand": need,
                "stock": max(stock, 0),
                "short": max(-stock, 0),
                "over": max(stock - s.freezer, 0),
            }
        )
        state = State(stock, waiting - arrived, [need, *state.past[: 2 * WEEK - 1]])
    return pd.DataFrame(rows)


def cost(log, s, days):
    """進めた結果から、1週間あたりの費用を求める。

    Parameters
    ----------
    log : pandas.DataFrame
        run の戻り値。
    s : Settings
        費用。
    days : collection of int
        納品する曜日。

    Returns
    -------
    dict
        保管・品切れ・納品の費用と合計（円/週）、不足の割合、冷凍庫に入らなかった日数。
    """
    weeks = len(log) / WEEK
    parts = {
        "保管": s.holding * log["stock"].sum() / weeks,
        "品切れ": s.shortage * log["short"].sum() / weeks,
        "納品": s.delivery * len(days),
    }
    return {
        **parts,
        "合計": sum(parts.values()),
        "rate": log["short"].sum() / log["demand"].sum(),
        "over_days": int((log["over"] > 0).sum()),
    }
