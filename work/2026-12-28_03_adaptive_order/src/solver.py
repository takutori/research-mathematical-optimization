"""納品する曜日と、直近の需要から発注量を出すルールを決める。入口は solve。"""

import csv
import json
import random
from dataclasses import dataclass, field, replace
from functools import cache
from itertools import combinations
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
DAYS = ("月", "火", "水", "木", "金", "土")
WEEK = len(DAYS)
# 1回の計算で見る日数。2週間。
HORIZON = 2 * WEEK
# 使うシナリオの数の上限。Gurobi の制限版（2,000変数）に収める。
LIMIT_SCENARIOS = 52
# ルールで決めるもの。
LEVEL, AMOUNT = "水準", "発注量"
RELAX = ("冷凍庫を広げる", "トラックを大きくする", "納品の曜日を増やす", "品切れを多く認める")


@dataclass(frozen=True)
class Settings:
    """費用と条件。

    holding、shortage は1ケースを1日持つ費用と、1ケースを1日待たせる費用（円）。delivery は納品1回の費用（円）。
    truck は1回の発注の上限、freezer は在庫の上限（ケース）。max_days は1週間の納品の回数の上限。
    rate は、不足の平均が需要の平均に占めてよい割合。lot は発注の単位（ケース）。
    stop_start は仕入れが止まり始める確率（1日あたり）、stop_mean は止まる日数の平均。
    """

    holding: float
    shortage: float
    delivery: float
    truck: int
    freezer: int
    max_days: int
    rate: float
    lot: int
    stop_start: float
    stop_mean: float


@dataclass(frozen=True)
class Scenario:
    """2週間の未来の一つ。demand は日ごとの需要、past は直前の日の需要（新しい順）、
    open は仕入れが届く日なら1、止まっていれば0。"""

    demand: tuple
    past: tuple
    open: tuple


@dataclass(frozen=True)
class Rule:
    """発注のルール。kind は決めるもの（LEVEL か AMOUNT）、days は納品する曜日の番号、
    base は曜日ごとの定数、slope は (曜日, 何日前) から係数への対応。"""

    kind: str
    days: tuple
    base: dict
    slope: dict

    def value(self, k, past):
        """曜日 k の、1次式の値（水準か発注量）を返す。past は直前の日の需要（新しい順）。"""
        return self.base[k] + sum(v * past[j - 1] for (a, j), v in self.slope.items() if a == k)

    def amount(self, k, past, position):
        """曜日 k の、丸める前の発注量を返す。position は、在庫 − 待たせている量 + 届いていない量。"""
        if k not in self.days:
            return 0.0
        return self.value(k, past) - (position if self.kind == LEVEL else 0)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」。value は1週間の費用の平均（円）、start は初めの在庫、
    parts は費用の内訳、extra は緩めた量。
    """

    status: str
    value: float | None = None
    rule: Rule | None = None
    start: float | None = None
    parts: dict = field(default_factory=dict)
    extra: float | None = None
    seconds: float = 0.0


@cache
def environment():
    """画面出力を止めた Gurobi の環境を作り、使い回す。

    Returns
    -------
    gurobipy.Env
        開始済みの環境。
    """
    return gp.Env(params={"OutputFlag": 0, "Threads": 1})


def read_data(folder=ROOT):
    """入力ファイルを読む。

    Parameters
    ----------
    folder : pathlib.Path
        入力ファイルのあるフォルダ。

    Returns
    -------
    tuple
        日ごとの需要（ケース、月曜から始まる）と Settings。

    Raises
    ------
    ValueError
        入力に不備がある場合。
    """
    with open(folder / "demand.csv", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    raw = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        demand = tuple(int(r["demand_case"]) for r in rows)
        weekdays = [r["weekday"] for r in rows]
        settings = Settings(
            raw["holding_yen"],
            raw["shortage_yen"],
            raw["delivery_yen"],
            raw["truck_case"],
            raw["freezer_case"],
            raw["max_days"],
            raw["shortage_rate"],
            raw["lot_case"],
            raw["stop_start_rate"],
            raw["stop_mean_days"],
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、値の形が違います: {error}") from error
    if any(d != DAYS[n % WEEK] for n, d in enumerate(weekdays)):
        raise ValueError("需要の記録は、月曜から土曜まで、抜けなく並べてください")
    check(demand, settings)
    return demand, settings


def check(demand, s):
    """入力の不備を調べる。

    Parameters
    ----------
    demand : sequence of int
        日ごとの需要。
    s : Settings
        費用と条件。

    Raises
    ------
    ValueError
        記録が短い、または範囲の外の値がある場合。
    """
    if len(demand) < 2 * HORIZON:
        raise ValueError("需要の記録は、4週間分以上必要です")
    if min(demand) < 0:
        raise ValueError("需要は、0以上の整数（ケース）にしてください")
    if min(s.holding, s.shortage, s.delivery, s.truck, s.freezer, s.rate) < 0:
        raise ValueError("費用と上限は、0以上にしてください")
    if s.max_days not in range(WEEK + 1) or s.lot < 1 or s.stop_mean < 1:
        raise ValueError("納品の回数は0〜6、発注の単位と止まる日数の平均は1以上にしてください")
    if not 0 <= s.stop_start < 1:
        raise ValueError("止まり始める確率は、0以上1未満にしてください")


def stop_path(length, s, rng):
    """仕入れが届くか止まるかを、日ごとに乱数で決める。

    Parameters
    ----------
    length : int
        日数。
    s : Settings
        止まり始める確率と、止まる日数の平均。
    rng : random.Random
        乱数。

    Returns
    -------
    tuple of int
        届く日は1、止まる日は0。止まった日の次の日は、確率 1/stop_mean で再開する。
    """
    path, stopped = [], False
    for _ in range(length):
        stopped = rng.random() >= 1 / s.stop_mean if stopped else rng.random() < s.stop_start
        path.append(int(not stopped))
    return tuple(path)


def scenarios(demand, week, s, count=LIMIT_SCENARIOS, seed=0):
    """指定した週より前の記録から、2週間ずつ切り出してシナリオにする。

    Parameters
    ----------
    demand : sequence of int
        日ごとの需要。
    week : int
        計画を立てる週の番号。この週より前の記録だけを使う。
    s : Settings
        条件。
    count : int
        シナリオの数の上限。新しい方から使う。
    seed : int
        仕入れが止まる日を決める乱数の種。

    Returns
    -------
    list of Scenario
        1週ずつずらして切り出した、2週間のシナリオ。
    """
    rng = random.Random(seed)
    found = []
    # 直前の1週間の需要も使うので、2週目から切り出す。
    for first in range(max(1, week - 1 - count), week - 1):
        t = first * WEEK
        past = tuple(reversed(demand[t - WEEK : t]))
        found.append(Scenario(tuple(demand[t : t + HORIZON]), past, stop_path(HORIZON, s, rng)))
    return found


def lagged(scenario, t, j):
    """シナリオの t 日目から見て、j 日前の需要を返す。"""
    return scenario.demand[t - j] if t >= j else scenario.past[j - t - 1]


def candidates(s, extra_days=0):
    """納品する曜日の組を、すべて並べる。

    Parameters
    ----------
    s : Settings
        条件。
    extra_days : int
        1週間の納品の回数の上限に足す数。

    Returns
    -------
    list of tuple of int
        1回以上、上限以下の、曜日の番号の組。
    """
    most = min(WEEK, s.max_days + extra_days)
    return [days for n in range(1, most + 1) for days in combinations(range(WEEK), n)]


def solve(
    futures, s, lags=3, kind=LEVEL, start=None, pending=0, days=None, finish=None, relax=None
):
    """納品の曜日と発注のルールを、シナリオの平均の費用が最小になるように決める。

    Parameters
    ----------
    futures : list of Scenario
        シナリオ。確率はすべて等しい。
    s : Settings
        費用と条件。
    lags : int
        何日前までの需要を見るか（0〜6）。0 なら、需要を見ない。
    kind : str
        ルールで決めるもの。LEVEL（補充する水準）か AMOUNT（発注量。教材の形）。
    start : float, optional
        初めの在庫（ケース）。負なら、待たせている量。指定しなければ、2週間後の平均と等しくなる
        0以上の値に決める。
    pending : float
        頼んだのに、まだ届いていない量。次に届く日に、まとめて届く。
    days : collection of int, optional
        納品する曜日を決めておくとき、その番号。
    finish : float, optional
        2週間後の在庫（届いていない量を含む）の平均の下限。
    relax : str, optional
        緩める条件。RELAX のどれか。指定すると、費用ではなく、緩める量を最小にする。

    Returns
    -------
    Result
        求解の結果。曜日の組ごとに線形計画を解き、最も良いものを返す。

    Raises
    ------
    ValueError
        シナリオがないか多すぎる、または引数が範囲の外の場合。
    """
    if not 1 <= len(futures) <= LIMIT_SCENARIOS:
        raise ValueError(f"シナリオは、1〜{LIMIT_SCENARIOS}個にしてください")
    if lags not in range(WEEK + 1) or kind not in (LEVEL, AMOUNT):
        raise ValueError("さかのぼる日数は0〜6、ルールの種類は水準か発注量にしてください")
    if relax == RELAX[2]:
        for more in range(1, WEEK - s.max_days + 1):
            wide = replace(s, max_days=s.max_days + more)
            found = solve(futures, wide, lags, kind, start, pending, None, finish)
            if found.status == "最適":
                return replace(found, extra=more)
        return Result("実行不能")
    trials = candidates(s) if days is None else [tuple(sorted(days))]
    best, seconds = Result("実行不能"), 0.0
    for trial in trials:
        found = plan(futures, s, trial, lags, kind, start, pending, finish, relax)
        seconds += found.seconds
        if found.status == "最適" and (best.value is None or found.value < best.value - 1e-6):
            best = found
    return replace(best, seconds=seconds)


def plan(futures, s, days, lags, kind, start, pending, finish, relax):
    """納品の曜日を決めたときの、最も良いルールを線形計画で求める。引数は solve と同じ。"""
    weeks, share = HORIZON / WEEK, 1 / len(futures)
    with gp.Model(env=environment()) as model:
        more = model.addVar(ub=GRB.INFINITY if relax else 0)
        room, truck, rate = (more if relax == RELAX[n] else 0 for n in (0, 1, 3))
        base = {k: model.addVar(lb=-GRB.INFINITY) for k in days}
        slope = {(k, j): model.addVar(lb=-GRB.INFINITY) for k in days for j in range(1, lags + 1)}
        first = model.addVar(lb=-GRB.INFINITY, ub=s.freezer)
        if start is not None:
            first.LB = first.UB = start
        held, short, ends = [], [], []
        for f in futures:
            before, waiting = first, pending
            for t in range(HORIZON):
                k = t % WEEK
                if k in days:
                    order = model.addVar()
                    if relax == RELAX[1]:
                        model.addConstr(order <= s.truck + truck)
                    else:
                        order.UB = s.truck
                    value = base[k] + gp.quicksum(
                        slope[k, j] * lagged(f, t, j) for j in range(1, lags + 1)
                    )
                    reached = order + before + waiting if kind == LEVEL else order
                    model.addConstr(reached == value)
                    waiting = waiting + order
                arrived = waiting if f.open[t] else 0
                waiting = 0 if f.open[t] else waiting
                stock, lack = model.addVar(), model.addVar()
                if relax == RELAX[0]:
                    model.addConstr(stock <= s.freezer + room)
                else:
                    stock.UB = s.freezer
                model.addConstr(before + arrived - f.demand[t] == stock - lack)
                before = stock - lack
                held.append(stock)
                short.append(lack)
            ends.append(before + waiting)
        if finish is not None:
            model.addConstr(share * gp.quicksum(ends) >= finish)
        elif start is None:
            first.LB = 0
            model.addConstr(share * gp.quicksum(ends) == first)
        need = sum(sum(f.demand) for f in futures)
        model.addConstr(gp.quicksum(short) <= s.rate * need + need * rate)
        parts = {
            "保管": s.holding * share / weeks * gp.quicksum(held),
            "品切れ": s.shortage * share / weeks * gp.quicksum(short),
            "納品": gp.LinExpr(s.delivery * len(days)),
        }
        model.setObjective(more if relax else gp.quicksum(parts.values()))
        model.optimize()
        if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", seconds=model.Runtime)
        if model.Status != GRB.OPTIMAL:
            raise RuntimeError(f"線形計画が解けませんでした（状態 {model.Status}）")
        return Result(
            "最適",
            model.ObjVal,
            Rule(kind, days, {k: v.X for k, v in base.items()}, {a: v.X for a, v in slope.items()}),
            first.X,
            {name: e.getValue() for name, e in parts.items()},
            more.X if relax else None,
            model.Runtime,
        )


def rounded(amount, s):
    """発注量を、発注の単位に四捨五入し、0から1回の上限までに収める。

    Parameters
    ----------
    amount : float
        ルールが出した量（ケース）。
    s : Settings
        発注の単位と上限。

    Returns
    -------
    int
        実際に頼む量（ケース）。
    """
    return s.lot * min(max(int(amount / s.lot + 0.5), 0), s.truck // s.lot)


def audit(futures, s, rule, start, pending=0, lots=False):
    """ルールをシナリオに当てはめ、モデルを使わずに費用と要望を確かめる。

    Parameters
    ----------
    futures : list of Scenario
        シナリオ。
    s : Settings
        費用と条件。
    rule : Rule
        発注のルール。
    start, pending : float
        初めの在庫と、届いていない量。
    lots : bool
        True なら、発注の単位に丸めた量を頼む。

    Returns
    -------
    dict
        value（1週間の費用、円）、parts（内訳）、rate（不足の割合）、problems（守れていない要望）。
    """
    held = short = 0.0
    problems = set()
    if len(rule.days) > s.max_days:
        problems.add(f"納品が週{len(rule.days)}回")
    for f in futures:
        stock, waiting = start, pending
        for t in range(HORIZON):
            past = [lagged(f, t, j) for j in range(1, WEEK + 1)]
            order = rule.amount(t % WEEK, past, stock + waiting)
            if lots:
                order = rounded(order, s)
            if not -1e-4 <= order <= s.truck + 1e-4:
                problems.add("発注量が0から上限までに入らない")
            waiting += order
            if f.open[t]:
                stock, waiting = stock + waiting, 0
            stock -= f.demand[t]
            if stock > s.freezer + 1e-4:
                problems.add("冷凍庫に入らない")
            held += max(stock, 0)
            short += max(-stock, 0)
    need = sum(sum(f.demand) for f in futures)
    if short > s.rate * need + 1e-2:
        problems.add("不足の割合が上限を超える")
    weeks = len(futures) * HORIZON / WEEK
    parts = {
        "保管": s.holding * held / weeks,
        "品切れ": s.shortage * short / weeks,
        "納品": s.delivery * len(rule.days),
    }
    return {
        "value": sum(parts.values()),
        "parts": parts,
        "rate": short / need if need else 0.0,
        "problems": sorted(problems),
    }
