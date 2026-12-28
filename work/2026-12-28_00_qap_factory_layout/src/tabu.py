"""設備の入れ替えを繰り返すタブーサーチ。最適の保証はない。

悪くなる入れ替えも受け入れて先へ進み、直前の配置へ戻る入れ替えを、しばらく禁止する。
"""

from dataclasses import dataclass, field

import numpy as np
from numba import njit


@dataclass(frozen=True)
class Search:
    """タブーサーチの結果。

    value は見つけた最小の運搬量（パレット・m）。要望を守る配置がなければ None。
    trail は反復ごとの運搬量、broken はその配置が破った要望の数、places は設備の区画の番号
    （行が反復、列が設備。最後の列は、運搬のない仮の設備）。
    """

    value: float | None
    plan: dict = field(default_factory=dict)
    trail: np.ndarray = field(default_factory=lambda: np.empty(0))
    broken: np.ndarray = field(default_factory=lambda: np.empty(0))
    places: np.ndarray = field(default_factory=lambda: np.empty((0, 0)))


def arrays(data):
    """入力を、番号で引ける行列に直す。空いた区画には、運搬のない仮の設備を置く。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict
        flow は設備の間のパレット数、dist は区画の間の距離、can は設備を区画に置けるか、
        near は区画が隣か、apart は隣に置けない設備の組、start は今の配置。
    """
    machines, zones = list(data.machines), list(data.zones)
    size = len(zones)
    flow = np.zeros((size, size))
    for (i, j), pallets in data.flows().items():
        a, b = machines.index(i), machines.index(j)
        flow[a, b] = flow[b, a] = pallets
    can = np.ones((size, size), dtype=np.bool_)
    for a, i in enumerate(machines):
        allowed = set(data.allowed(i))
        can[a] = [k in allowed for k in zones]
    start = [zones.index(it.zone) for it in data.machines.values()]
    start += [k for k in range(size) if k not in start]
    return {
        "flow": flow,
        "dist": np.array([[data.distance(k, m) for m in zones] for k in zones], dtype=float),
        "can": can,
        "near": np.array([[m in data.neighbors(k) for m in zones] for k in zones]),
        "apart": np.array(
            [[machines.index(a), machines.index(b)] for a, b in data.apart], dtype=np.int64
        ).reshape(-1, 2),
        "start": np.array(start, dtype=np.int64),
    }


@njit(cache=True)
def violations(place, start, count, can, near, apart, max_moves):
    """配置が破った要望の数を数える。動かす台数は、上限を超えた分を数える。"""
    broken = moved = 0
    for i in range(count):
        broken += not can[i, place[i]]
        moved += place[i] != start[i]
    for a, b in apart:
        broken += near[place[a], place[b]]
    return broken + max(0, moved - max_moves)


@njit(cache=True)
def run(flow, dist, can, near, apart, start, count, max_moves, rounds, tenure, seed):
    """入れ替えを rounds 回繰り返し、要望を守る一番良い配置を返す。"""
    np.random.seed(seed)
    size = len(start)
    place, best = start.copy(), start.copy()
    until = np.zeros((size, size), dtype=np.int64)
    value = 0.0
    for i in range(count):
        for j in range(i):
            value += flow[i, j] * dist[place[i], place[j]]
    broken = violations(place, start, count, can, near, apart, max_moves)
    best_value = value if broken == 0 else np.inf
    fine = max(value, 1.0) / count
    streak, stale = 0, 0
    trail, wrong = np.empty(rounds + 1), np.empty(rounds + 1, dtype=np.int64)
    trail[0], wrong[0] = value, broken
    history = np.empty((rounds + 1, size), dtype=np.int64)
    history[0] = place
    for t in range(1, rounds + 1):
        pick_a, pick_b, pick_score, pick_value, pick_broken = -1, -1, np.inf, 0.0, 0
        for a in range(count):
            for b in range(a + 1, size):
                k, m = place[a], place[b]
                if (can[a, k] and not can[a, m]) or (b < count and can[b, m] and not can[b, k]):
                    continue
                change = 0.0
                for j in range(count):
                    if j != a and j != b:
                        gap = dist[m, place[j]] - dist[k, place[j]]
                        change += (flow[a, j] - flow[b, j]) * gap
                place[a], place[b] = m, k
                bad = violations(place, start, count, can, near, apart, max_moves)
                place[a], place[b] = k, m
                record = bad == 0 and value + change < best_value - 1e-9
                if until[a, m] >= t and until[b, k] >= t and not record:
                    continue
                score = value + change + fine * bad + 1e-6 * np.random.random()
                if score < pick_score:
                    pick_a, pick_b, pick_score = a, b, score
                    pick_value, pick_broken = value + change, bad
        if pick_a >= 0:
            k, m = place[pick_a], place[pick_b]
            until[pick_a, k] = t + tenure + np.random.randint(0, tenure + 1)
            until[pick_b, m] = t + tenure + np.random.randint(0, tenure + 1)
            place[pick_a], place[pick_b] = m, k
            value, broken = pick_value, pick_broken
        trail[t], wrong[t], history[t] = value, broken, place
        streak = max(streak, 0) + 1 if broken else min(streak, 0) - 1
        if abs(streak) >= 5:
            fine *= 1.5 if streak > 0 else 1 / 1.5
            streak = 0
        stale += 1
        if broken == 0 and value < best_value - 1e-9:
            best_value, best, stale = value, place.copy(), 0
    return best_value, best, trail, wrong, history


def search(data, rounds=20000, seed=0, tenure=None):
    """タブーサーチで、運搬量の小さい配置を探す。

    Parameters
    ----------
    data : Data
        入力。
    rounds : int
        入れ替えの回数。
    seed : int
        乱数の種。同じ種なら同じ結果になる。
    tenure : int, optional
        元の区画へ戻るのを禁じる最短の回数。最長はその2倍。省略すると区画の数の半分。

    Returns
    -------
    Search
        見つけた配置と、途中の記録。
    """
    a = arrays(data)
    tenure = len(data.zones) // 2 if tenure is None else tenure
    value, best, trail, wrong, history = run(
        a["flow"],
        a["dist"],
        a["can"],
        a["near"],
        a["apart"],
        a["start"],
        len(data.machines),
        data.max_moves,
        rounds,
        tenure,
        seed,
    )
    if not np.isfinite(value):
        return Search(None, {}, trail, wrong, history)
    zones = list(data.zones)
    plan = {i: zones[best[n]] for n, i in enumerate(data.machines)}
    return Search(float(value), plan, trail, wrong, history)
