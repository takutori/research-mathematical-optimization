"""所要日数がばらつく輸送手配を、納期遵守確率の制約付き最短路として解く。"""

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from graphlib import TopologicalSorter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TOLERANCE = 1e-9


@dataclass(frozen=True)
class Service:
    """輸送または作業一件。durations は (所要日数, 確率) の組。運行間隔0は随時開始。"""

    id: str
    from_state: str
    to_state: str
    operation: str
    cost_yen: int
    co2_kg: int
    interval_day: int
    first_day: int
    durations: tuple[tuple[int, float], ...]


@dataclass(frozen=True)
class Plan:
    """手配の列と、その費用・排出量・納期遵守確率。"""

    cost_yen: int
    co2_kg: int
    on_time: float
    ids: tuple[str, ...]


def read_services(services=ROOT / "services.csv", records=ROOT / "records.csv"):
    """サービス表と実績を読み、所要日数の経験分布を付ける。

    Parameters
    ----------
    services : Path
        サービス表の CSV。
    records : Path
        所要日数の実績の CSV。

    Returns
    -------
    list of Service
        原票順のサービス。確率は、その日数だった実績の割合。

    Raises
    ------
    ValueError
        欠損、重複 ID、負の値、実績のないサービス、未登録のサービスの
        実績がある場合。
    """
    history = defaultdict(Counter)
    with records.open(encoding="utf-8-sig", newline="") as source:
        for line, row in enumerate(csv.DictReader(source), 2):
            if not (row.get("service_id") and row.get("days")):
                raise ValueError(f"実績の{line}行目に欠損があります")
            days = int(row["days"])
            if days < 0:
                raise ValueError(f"実績の{line}行目の所要日数が負です")
            history[row["service_id"]][days] += 1
    result, seen = [], set()
    with services.open(encoding="utf-8-sig", newline="") as source:
        for line, row in enumerate(csv.DictReader(source), 2):
            if any(not (value or "").strip() for value in row.values()):
                raise ValueError(f"サービス表の{line}行目に欠損があります")
            for key in ("cost_yen", "co2_kg", "interval_day", "first_day"):
                row[key] = int(row[key])
                if row[key] < 0:
                    raise ValueError(f"サービス表の{line}行目の{key}が負です")
            if row["id"] in seen:
                raise ValueError(f"重複したサービスID {row['id']}")
            seen.add(row["id"])
            counts = history.get(row["id"])
            if not counts:
                raise ValueError(f"{row['id']} の実績がありません")
            total = sum(counts.values())
            row["durations"] = tuple((d, n / total) for d, n in sorted(counts.items()))
            result.append(Service(**row))
    if unknown := set(history) - seen:
        raise ValueError(f"サービス表にない実績があります: {sorted(unknown)}")
    return result


def departure(service, ready_day):
    """準備ができた日から、実際に出発・着手する日を求める。

    Parameters
    ----------
    service : Service
        使うサービス。
    ready_day : int
        準備ができた日。計画の基準日（月曜）を0とする。

    Returns
    -------
    int
        出発日。準備した日に便があれば、その便に乗れる。
    """
    gap = service.interval_day
    return ready_day + (service.first_day - ready_day) % gap if gap else ready_day


def transition(service, last_day):
    """準備日の分布を到着日の分布に変える行列を作る。

    Parameters
    ----------
    service : Service
        使うサービス。
    last_day : int
        納期の日。これより後の到着は区別せず、確率を捨てる。

    Returns
    -------
    numpy.ndarray
        行が準備日、列が到着日の確率。大きさは (last_day+1, last_day+1)。
    """
    matrix = np.zeros((last_day + 1, last_day + 1))
    for ready in range(last_day + 1):
        start = departure(service, ready)
        for days, probability in service.durations:
            if start + days <= last_day:
                matrix[ready, start + days] += probability
    return matrix


def _dominated(cost, co2, curve, kept):
    """残した候補のどれかが、費用・排出量・到着日の分布で劣らないかを調べる。"""
    return any(
        c <= cost and g <= co2 and np.all(f >= curve - TOLERANCE)
        for c, g, f, *_ in kept
    )


def search(services, start_day, due_day, co2_limit, target, stats=None):
    """納期遵守確率と排出量を守る手配のうち、支配されないものを求める。

    Parameters
    ----------
    services : list of Service
        非巡回のサービス。始点は S、終点は T。
    start_day : int
        出荷できる日。
    due_day : int
        納期の日。その日の到着は間に合ったとみなす。
    co2_limit : float
        排出量の上限（kg）。
    target : float
        必要な納期遵守確率。
    stats : dict or None
        渡すと、残した候補の総数 labels を書き込む。

    Returns
    -------
    list of Plan
        費用・排出量・納期遵守確率の三つで、互いに支配されない手配。

    Notes
    -----
    点ごとに（費用、排出量、到着日の累積分布）を持つ。出発日は準備日の
    非減少関数で、所要日数は互いに独立なので、三つとも劣らない候補が
    あれば他方を捨てられる。途中で組み直せる場合の確率を上界に使い、
    目標に届かない候補も捨てる。
    """
    if start_day > due_day:
        return []
    graph = TopologicalSorter()
    outgoing = defaultdict(list)
    for service in services:
        graph.add(service.to_state, service.from_state)
        outgoing[service.from_state].append(service)
    order = list(graph.static_order())
    matrices = {s.id: transition(s, due_day) for s in services}

    zeros = np.zeros(due_day + 1)
    reach = {"T": np.ones(due_day + 1)}
    least = {"T": 0}
    for state in reversed(order):
        if state != "T":
            nexts = outgoing[state]
            values = [matrices[s.id] @ reach[s.to_state] for s in nexts]
            reach[state] = np.max(values, axis=0) if values else zeros
            least[state] = min(
                (s.co2_kg + least[s.to_state] for s in nexts), default=float("inf")
            )

    arrival = zeros.copy()
    arrival[start_day] = 1
    labels = defaultdict(list)
    labels["S"].append((0, 0, arrival, ()))
    count = 0
    for state in order:
        kept = []
        for cost, co2, mass, ids in sorted(
            labels.pop(state, []), key=lambda x: (x[0], x[1], -x[2].cumsum().sum())
        ):
            curve = mass.cumsum()
            if state == "T":
                curve = curve[-1:]
            if not _dominated(cost, co2, curve, kept):
                kept.append((cost, co2, curve, mass, ids))
        count += len(kept)
        if state == "T":
            if stats is not None:
                stats["labels"] = count
            return [Plan(c, g, float(f[-1]), ids) for c, g, f, _, ids in kept]
        for cost, co2, _, mass, ids in kept:
            for service in outgoing[state]:
                after = service.to_state
                emitted = co2 + service.co2_kg
                if emitted + least[after] > co2_limit:
                    continue
                moved = mass @ matrices[service.id]
                if moved @ reach[after] < target - TOLERANCE:
                    continue
                labels[after].append(
                    (cost + service.cost_yen, emitted, moved, (*ids, service.id))
                )
    return []


def solve(services, start_day=0, due_day=35, co2_limit=8000, target=0.95):
    """納期遵守確率を満たす最安の手配を求める。

    Parameters
    ----------
    services : list of Service
        所要日数の分布が付いたサービス。
    start_day : int
        出荷できる日。基準の月曜を0とする。
    due_day : int
        納期の日。
    co2_limit : float
        排出量の上限（kg）。
    target : float
        必要な納期遵守確率。0以上1以下。

    Returns
    -------
    Plan or None
        最安の手配。同額なら遵守確率が高い方、次に排出量が少ない方。
        条件を満たす手配がなければ None。

    Raises
    ------
    ValueError
        開始日が負、または目標の確率が0以上1以下でない場合。
    """
    if start_day < 0 or not 0 <= target <= 1:
        raise ValueError("開始日は0以上、目標の確率は0以上1以下で指定してください")
    plans = search(services, start_day, due_day, co2_limit, target)
    return min(plans, key=lambda p: (p.cost_yen, -p.on_time, p.co2_kg), default=None)


def evaluate(services, ids, start_day=0, due_day=35):
    """手配の列を順にたどり、費用・排出量・到着日の分布を独立に計算する。

    Parameters
    ----------
    services : list of Service
        元のサービス。
    ids : sequence of str
        S から T までの手配順。
    start_day : int
        出荷できる日。
    due_day : int
        納期の日。

    Returns
    -------
    tuple of (Plan, list of dict)
        集計結果と、手配ごとの到着日の分布 arrivals（日 → 確率）。

    Raises
    ------
    ValueError
        サービスがない、接続が不正、または終点に着かない場合。
    """
    by_id = {s.id: s for s in services}
    state, cost, co2, rows = "S", 0, 0, []
    arrivals = {start_day: 1.0}
    for code in ids:
        service = by_id.get(code)
        if service is None or service.from_state != state:
            raise ValueError(f"{state} から {code} は選べません")
        after = defaultdict(float)
        for ready, p in arrivals.items():
            for days, probability in service.durations:
                after[departure(service, ready) + days] += p * probability
        arrivals = dict(sorted(after.items()))
        cost += service.cost_yen
        co2 += service.co2_kg
        state = service.to_state
        rows.append({"id": code, "operation": service.operation, "arrivals": arrivals})
    if state != "T":
        raise ValueError("工場に到着していません")
    on_time = sum(p for day, p in arrivals.items() if day <= due_day)
    return Plan(cost, co2, on_time, tuple(ids)), rows
