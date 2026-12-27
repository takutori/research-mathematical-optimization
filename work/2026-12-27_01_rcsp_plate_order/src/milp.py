"""動的計画法の答えを確かめるための、混合整数線形計画による別解法。"""

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array


def solve_milp(quotes, deadline_h=64, qa_limit=240, time_limit_s=10):
    """同じ手配問題を HiGHS で解き、最小費用を返す。

    Parameters
    ----------
    quotes : list of Quote
        非巡回の手配候補。
    deadline_h : int
        引渡し期限（時間）。
    qa_limit : int
        品質担当の上限（分）。
    time_limit_s : float
        求解の制限時間（秒）。

    Returns
    -------
    tuple of (str, int or None)
        状態（「最適」「実行不能」「未確定」）と、最適と証明できた費用（円）。

    Notes
    -----
    変数は順に、見積の選択 x、開始時刻 S、便の番号 n、各点の準備時刻 w。
    式は document/knowledge/problem_cases/time_dependent_rcsp.md の
    混合整数線形計画による表現に対応する。
    """
    states = sorted(
        {s for q in quotes for s in (q.from_state, q.to_state)} | {"S", "T"}
    )
    index = {state: i for i, state in enumerate(states)}
    m, size = len(quotes), 3 * len(quotes) + len(states)
    rows, cols, values, lower, upper = [], [], [], [], []

    def add(terms, low, high):
        for col, value in terms:
            rows.append(len(lower))
            cols.append(col)
            values.append(value)
        lower.append(low)
        upper.append(high)

    flow = {state: [] for state in states}
    for k, quote in enumerate(quotes):
        flow[quote.from_state].append((k, 1))
        flow[quote.to_state].append((k, -1))
    for state in states:
        balance = (state == "S") - (state == "T")
        add(flow[state], balance, balance)

    high = np.concatenate(
        [
            np.ones(m),
            np.full(m, deadline_h),
            np.full(m, np.inf),
            np.full(len(states), deadline_h),
        ]
    )
    high[3 * m + index["S"]] = 0
    for k, quote in enumerate(quotes):
        ready = 3 * m + index[quote.from_state]
        done = 3 * m + index[quote.to_state]
        big = deadline_h + quote.elapsed_h
        add([(m + k, 1), (ready, -1), (k, -deadline_h)], -deadline_h, np.inf)
        add([(done, 1), (m + k, -1), (k, -big)], quote.elapsed_h - big, np.inf)
        if quote.interval_h:
            add([(m + k, 1), (2 * m + k, -quote.interval_h)], 0, 0)
        else:
            high[2 * m + k] = 0
    add([(k, quote.qa_min) for k, quote in enumerate(quotes)], -np.inf, qa_limit)

    matrix = coo_array((values, (rows, cols)), shape=(len(lower), size)).tocsr()
    result = milp(
        np.concatenate([[quote.cost_yen for quote in quotes], np.zeros(size - m)]),
        constraints=LinearConstraint(matrix, lower, upper),
        bounds=Bounds(0, high),
        integrality=np.concatenate(
            [np.ones(m), np.zeros(m), np.ones(m), np.zeros(len(states))]
        ),
        options={"time_limit": time_limit_s, "mip_rel_gap": 0},
    )
    if result.status == 0:
        return "最適", round(result.fun)
    return ("実行不能" if result.status == 2 else "未確定"), None
