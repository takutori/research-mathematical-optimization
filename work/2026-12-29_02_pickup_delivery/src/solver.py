"""どのトラックが、どの荷物を、どの順に積んで降ろすかを決める。入口は solve。"""

import csv
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("トラックを借りる", "荷物を翌日に回す", "納期を遅らせてもらう")
RULES = ("どの地点でも上限を守る", "荷物の合計を上限以下にする", "積み合わせない")
ROUTE_LIMIT = 2000


@dataclass(frozen=True)
class Job:
    """運ぶ荷物。

    origin と dest は積む場所と降ろす場所の番号、load はパレットの枚数、minutes は積むのにも
    降ろすのにもかかる時間（分）、ready は積み始めてよい最も早い時刻、due は降ろし始める
    最も遅い時刻（0時からの分）。
    """

    name: str
    origin: int
    dest: int
    load: int
    minutes: int
    ready: int
    due: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    places は (名前, x, y) の並びで、0番が車庫。travel[i][j] は移動時間（分）。
    capacity は積載量（枚）、trucks は台数、max_jobs は1台が運ぶ荷物の数の上限、start と end は
    車庫を開ける時刻と閉める時刻、truck_yen は1台を出す費用、minute_yen は移動1分の費用。
    """

    places: tuple
    jobs: tuple
    travel: tuple
    capacity: int
    trucks: int
    max_jobs: int
    start: int
    end: int
    truck_yen: int
    minute_yen: int


@dataclass(frozen=True)
class Route:
    """1台の回り方。

    stops は作業の並びで、k は荷物 k を積むこと、-k は降ろすことを表す（k は1以上）。
    travel は移動時間の合計（分）、depart は車庫を出る時刻、back は戻る時刻、cost は費用（円）。
    """

    stops: tuple
    travel: int
    depart: int
    back: int
    cost: int

    @property
    def jobs(self):
        """運ぶ荷物の番号。"""
        return frozenset(k for k in self.stops if k > 0)


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は 最適・実行不能・未確定。routes は使うルート、cost は費用の合計（円）、amount は
    緩めた量、skipped は翌日に回す荷物の番号、candidates は書き出したルートの数、bound は
    整数の条件を外した費用、seconds は選ぶ計算の時間（秒）。
    """

    status: str
    routes: tuple = ()
    cost: int | None = None
    amount: int | None = None
    skipped: tuple = ()
    candidates: int = 0
    bound: float | None = None
    seconds: float = 0.0


def minute_of(text):
    """「8:30」を、0時からの分に直す。"""
    hour, minute = text.split(":")
    return 60 * int(hour) + int(minute)


def clock(minute):
    """0時からの分を「8:30」の形にする。"""
    return f"{int(minute) // 60}:{int(minute) % 60:02d}"


def check(data):
    """入力の範囲と形を確かめる。

    Raises
    ------
    ValueError
        名前の重複、同じ場所で積み降ろしする荷物、表の大きさの不一致などがあるとき。
    """
    size, names = len(data.places), [p[0] for p in data.places]
    if not data.jobs:
        raise ValueError("荷物がありません")
    if len(set(names)) != size or len({j.name for j in data.jobs}) != len(data.jobs):
        raise ValueError("場所か荷物の名前が重複しています")
    if len(data.travel) != size or any(len(row) != size for row in data.travel):
        raise ValueError("移動時間の表の大きさが、場所の数と合いません")
    for i in range(size):
        if data.travel[i][i] != 0 or any(data.travel[i][j] <= 0 for j in range(size) if j != i):
            raise ValueError("移動時間は、同じ場所なら0、違う場所なら正の数にしてください")
    for j in data.jobs:
        if not (1 <= j.origin < size and 1 <= j.dest < size) or j.origin == j.dest:
            raise ValueError(f"{j.name}：積む場所と降ろす場所を確かめてください")
        if j.load < 1 or j.load != int(j.load) or j.minutes < 0:
            raise ValueError(f"{j.name}：枚数は1以上の整数、作業時間は0以上にしてください")
        if j.ready > j.due:
            raise ValueError(f"{j.name}：納期が、積める時刻より前です")
    if data.capacity < 1 or data.trucks < 0 or data.max_jobs < 1 or data.start >= data.end:
        raise ValueError("積載量、台数、荷物の数の上限、営業時間を確かめてください")
    if min(data.truck_yen, data.minute_yen) < 0:
        raise ValueError("費用は0以上にしてください")


def read_data(folder=ROOT):
    """案件のフォルダから入力を読む。

    Parameters
    ----------
    folder : pathlib.Path
        places.csv、jobs.csv、travel.csv、settings.json のあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。
    """

    def table(name):
        with (folder / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    places = tuple((r["name"], float(r["x_km"]), float(r["y_km"])) for r in table("places.csv"))
    names = [p[0] for p in places]
    rows = {r["from"]: r for r in table("travel.csv")}
    try:
        travel = tuple(tuple(int(rows[a][b]) for b in names) for a in names)
        jobs = tuple(
            Job(
                r["name"],
                names.index(r["origin"]),
                names.index(r["dest"]),
                int(r["load"]),
                int(r["minutes"]),
                minute_of(r["ready"]),
                minute_of(r["due"]),
            )
            for r in table("jobs.csv")
        )
    except (KeyError, ValueError) as error:
        raise ValueError(f"場所の名前か値が正しくありません：{error}") from error
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    s |= {"start": minute_of(s["start"]), "end": minute_of(s["end"])}
    data = Data(places, jobs, travel, **s)
    check(data)
    return data


def place_of(data, stop):
    """作業をする場所の番号。"""
    job = data.jobs[abs(stop) - 1]
    return job.origin if stop > 0 else job.dest


def timeline(data, stops, depart, stretch=None):
    """決めた時刻に車庫を出て、できるだけ早く回ったときの時刻と積荷を計算し、違反を調べる。

    求解とルートの書き出しは使わない。

    Parameters
    ----------
    data : Data
        入力。
    stops : sequence of int
        作業の並び。
    depart : float
        車庫を出る時刻。
    stretch : callable, optional
        移動か作業のたびに呼び、かかる時間に掛ける倍率を返す関数。

    Returns
    -------
    tuple
        (行の並び, 戻る時刻, 違反の並び)。行は (種類, 作業, 場所, 始まり, 終わり, 積荷) で、
        種類は 移動・待ち・積む・降ろす、積荷はその間に積んでいる枚数。
    """
    stretch = stretch or (lambda: 1)
    rows, problems, now, here, load, on, done = [], [], depart, 0, 0, set(), set()
    if depart < data.start:
        problems.append("営業の前に車庫を出る")
    for stop in stops:
        k = abs(stop)
        job, place = data.jobs[k - 1], place_of(data, stop)
        arrive = now + data.travel[here][place] * stretch()
        rows.append(("移動", stop, place, now, arrive, load))
        begin = max(arrive, job.ready) if stop > 0 else arrive
        if begin > arrive:
            rows.append(("待ち", stop, place, arrive, begin, load))
        now, here = begin + job.minutes * stretch(), place
        if stop > 0:
            if k in on or k in done:
                problems.append(f"{job.name}を2回積む")
            on.add(k)
            load += job.load
            rows.append(("積む", stop, place, begin, now, load))
            if load > data.capacity:
                problems.append(f"{job.name}を積むと{load - data.capacity}枚積みすぎる")
        else:
            if k not in on:
                problems.append(f"{job.name}を、積む前に降ろす")
            on.discard(k)
            done.add(k)
            rows.append(("降ろす", stop, place, begin, now, load))
            load -= job.load
            if begin > job.due:
                problems.append(f"{job.name}が{begin - job.due:.0f}分遅れる")
    back = now + data.travel[here][0] * stretch()
    rows.append(("移動", None, 0, now, back, load))
    if on:
        problems.append("降ろしていない荷物がある")
    if back > data.end:
        problems.append(f"車庫に戻るのが{back - data.end:.0f}分遅れる")
    if len(done) > data.max_jobs:
        problems.append("1台が運ぶ荷物が多すぎる")
    return rows, back, problems


def route_of(data, stops):
    """作業の並びから、最初の荷物を待たずに積める時刻に車庫を出るルートを作る。"""
    travel, here = 0, 0
    for place in (*(place_of(data, s) for s in stops), 0):
        travel, here = travel + data.travel[here][place], place
    first = data.jobs[stops[0] - 1]
    depart = max(data.start, first.ready - data.travel[0][first.origin])
    back = timeline(data, stops, depart)[1]
    cost = data.truck_yen + data.minute_yen * travel
    return Route(tuple(stops), travel, depart, back, cost)


def list_routes(data, rule=RULES[0]):
    """1台で運べる荷物の組ごとに、移動が最も短いルートを1本ずつ書き出す。

    作業を1つずつ後ろにつなぐ。「済んだ荷物、積んでいる荷物、今いる場所」が同じ途中経過の
    うち、時刻も移動時間も他より良くないものは捨てる。その先でできることは同じで、時刻が
    早く移動が短いほうが必ず有利だからである。

    Parameters
    ----------
    data : Data
        入力。
    rule : str
        積み方の決まり。RULES のどれか。

    Returns
    -------
    list of Route
        書き出したルート。
    """
    check(data)
    c, jobs, best = data.travel, data.jobs, {}
    level = {(0, 0, 0): [(data.start, 0, ())]}

    @cache
    def load_of(mask):
        return sum(job.load for k, job in enumerate(jobs) if mask >> k & 1)

    def can_load(done, on, job):
        if rule == RULES[2]:
            return not on and job.load <= data.capacity
        kept = on if rule == RULES[0] else on | done
        return load_of(kept) + job.load <= data.capacity

    for _ in range(2 * min(data.max_jobs, len(jobs))):
        after = {}
        for (done, on, here), labels in level.items():
            for k, job in enumerate(jobs):
                bit = 1 << k
                if done & bit:
                    continue
                drop = bool(on & bit)
                if not drop:
                    full = (done | on).bit_count() == data.max_jobs
                    if full or not can_load(done, on, job):
                        continue
                place = job.dest if drop else job.origin
                key = (done | bit, on ^ bit, place) if drop else (done, on | bit, place)
                for now, travel, stops in labels:
                    begin = now + c[here][place]
                    if drop and begin > job.due:
                        continue
                    begin = begin if drop else max(begin, job.ready)
                    stop = -(k + 1) if drop else k + 1
                    label = (begin + job.minutes, travel + c[here][place], (*stops, stop))
                    keep_best(after.setdefault(key, []), label)
        for (done, on, here), labels in after.items():
            if on:
                continue
            for now, travel, stops in labels:
                if now + c[here][0] <= data.end:
                    found = (travel + c[here][0], stops)
                    best[done] = min(best.get(done, found), found)
        level = {key: labels for key, labels in after.items() if labels}
    return [route_of(data, stops) for _, stops in best.values()]


def keep_best(labels, new):
    """時刻と移動時間の両方で負けている途中経過を除きながら、new を加える。"""
    for old in labels:
        if old[0] <= new[0] and old[1] <= new[1]:
            return
    labels[:] = [old for old in labels if not (new[0] <= old[0] and new[1] <= old[1])]
    labels.append(new)


def solve(data, relax=None, limit_s=30, rule=RULES[0]):
    """ルートを書き出し、費用の合計が最小の組を選ぶ。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        RELAX の初めの2つのどれか。指定すると、その条件を緩める量を最小にし、その中で費用を
        最小にする。
    limit_s : float
        選ぶ計算の制限時間（秒）。
    rule : str
        積み方の決まり。RULES のどれか。

    Returns
    -------
    Result
        使うルート。

    Raises
    ------
    ValueError
        ルートの数が、Gurobi 制限版で扱える数を超えたとき。
    """
    routes, ids = list_routes(data, rule), range(1, len(data.jobs) + 1)
    if len(routes) + len(ids) + 1 > ROUTE_LIMIT:
        raise ValueError(f"ルートが{len(routes):,}本あり、制限版で扱える数を超えました")
    with gp.Env(params={"OutputFlag": 0}) as env, gp.Model(env=env) as m:
        m.Params.MIPGap, m.Params.MIPGapAbs = 0, 0.5
        m.Params.TimeLimit, m.Params.Threads, m.Params.Seed = limit_s, 4, 1
        x = m.addVars(len(routes), vtype=GRB.BINARY)
        skip = m.addVars(ids, vtype=GRB.BINARY, ub=1 if relax == RELAX[1] else 0)
        rent = m.addVar(vtype=GRB.INTEGER, ub=GRB.INFINITY if relax == RELAX[0] else 0)
        for k in ids:
            used = gp.quicksum(x[r] for r, v in enumerate(routes) if k in v.jobs)
            m.addConstr(used + skip[k] == 1)
        m.addConstr(x.sum() <= data.trucks + rent)
        amount = {None: None, RELAX[0]: rent, RELAX[1]: skip.sum()}[relax]
        seconds, need = 0.0, None

        def failed():
            status = "実行不能" if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD) else "未確定"
            return Result(status, candidates=len(routes), seconds=seconds)

        if amount is not None:
            m.setObjective(amount)
            m.optimize()
            seconds += m.Runtime
            if m.Status != GRB.OPTIMAL:
                return failed()
            need = round(m.ObjVal)
            m.addConstr(amount == need)
        m.setObjective(gp.quicksum(v.cost * x[r] for r, v in enumerate(routes)))
        m.optimize()
        seconds += m.Runtime
        if not m.SolCount:
            return failed()
        chosen = [v for r, v in enumerate(routes) if x[r].X > 0.5]
        skipped = tuple(k for k in ids if skip[k].X > 0.5)
        status = "最適" if m.Status == GRB.OPTIMAL else "未確定"
        loose = m.relax()
        loose.Params.OutputFlag = 0
        loose.optimize()
        chosen.sort(key=lambda v: (v.depart, v.stops))
        cost = sum(v.cost for v in chosen)
        return Result(
            status, tuple(chosen), cost, need, skipped, len(routes), loose.ObjVal, seconds
        )


def audit(data, routes, skipped=()):
    """計画全体を、入力から検算する。

    Returns
    -------
    tuple
        (費用の合計, 違反の並び)。
    """
    problems, cost = [], 0
    for v in routes:
        rows, _, wrong = timeline(data, v.stops, v.depart)
        problems += wrong
        moved = sum(finish - begin for kind, *_, begin, finish, _ in rows if kind == "移動")
        cost += data.truck_yen + data.minute_yen * moved
    served = sorted(k for v in routes for k in v.stops if k > 0)
    if served != sorted(set(range(1, len(data.jobs) + 1)) - set(skipped)):
        problems.append("運ばない荷物か、2回運ぶ荷物がある")
    if len(routes) > data.trucks:
        problems.append(f"トラックが{len(routes) - data.trucks}台足りない")
    return cost, problems


def empty_minutes(data, routes):
    """荷物を積まずに走る時間の合計（分）。"""
    rows = [row for v in routes for row in timeline(data, v.stops, v.depart)[0]]
    return sum(row[4] - row[3] for row in rows if row[0] == "移動" and row[5] == 0)
