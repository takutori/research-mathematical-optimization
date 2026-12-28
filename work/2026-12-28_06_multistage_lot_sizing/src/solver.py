"""部品から製品までの、どの品目を、どの日に、何箱作るかを決める。入口は solve。"""

import csv
import json
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cache, cached_property
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("残業する", "受注を減らす", "部品を外から買う")
DAY_MINUTES = 1440


@dataclass(frozen=True)
class Item:
    """品目。製品も部品も同じ形で書く。

    stage は作る工程、minutes は1個の時間（分）、setup_minutes と setup_yen は段取り1回の時間と費用、
    holding は1個を1日持つ費用（円）、start は始めの在庫、finish は最後の日に残す在庫（個）、
    lot は1箱の個数。
    """

    stage: str
    minutes: float
    setup_minutes: float
    setup_yen: float
    holding: float
    start: int
    finish: int
    lot: int


@dataclass(frozen=True)
class Data:
    """入力データ。

    items は名前から Item への対応。bom は (部品, 親) から、親1個に使う部品の個数への対応。
    demand は製品から日ごとの出荷量への対応。capacity は工程から日ごとの作業時間（分）への対応。
    """

    items: dict
    bom: dict
    demand: dict
    capacity: dict

    @property
    def days(self):
        """計画する日数。"""
        return len(next(iter(self.capacity.values())))

    @cached_property
    def order(self):
        """製品から部品へ向かう順に並べた品目。親が必ず先に来る。"""
        left, found = dict.fromkeys(self.items), []
        while left:
            ready = [p for p in left if not any(c == p and q in left for c, q in self.bom)]
            if not ready:
                raise ValueError("部品表が輪になっています")
            found += ready
            for p in ready:
                del left[p]
        return found

    def parents(self, part):
        """部品を使う親と、1個あたりの個数。"""
        return {q: n for (p, q), n in self.bom.items() if p == part}

    def shipped(self, name, day):
        """day 日目に出荷する量（個）。部品なら0。"""
        return self.demand[name][day] if name in self.demand else 0

    def due(self):
        """製品の需要を、部品の「いつまでに、何個できていればよいか」に直す。

        部品は、作った翌日から使える。親が t 日目までに要るなら、部品は t-1 日目までに要る。

        Returns
        -------
        dict
            品目から、{日: 個数} への対応。日は0から。-1以前は、始めの在庫で足りている必要がある分。
        """
        found = {}
        for p in self.order:
            need = defaultdict(int)
            for t in range(self.days):
                need[t] += self.shipped(p, t)
            need[self.days - 1] += self.items[p].finish
            for q, n in self.parents(p).items():
                for t, amount in found[q].items():
                    need[t - 1] += n * amount
            found[p] = need
        return found

    def net(self):
        """due から、始めの在庫で足りる分を、早い日から引く。

        始めの在庫には、親の在庫に組み込まれた分も数える（エシェロン在庫）。

        Returns
        -------
        dict
            品目から、日ごとの、これから作る必要がある個数への対応。-1日目以前に足りない分は、
            キー -1 にまとめる。
        """
        echelon, found = {}, {}
        for p, need in self.due().items():
            echelon[p] = self.items[p].start + sum(
                n * echelon[q] for q, n in self.parents(p).items()
            )
            left, rest = echelon[p], defaultdict(int)
            for t in sorted(need):
                used = min(left, need[t])
                left -= used
                rest[max(t, -1)] += need[t] - used
            found[p] = rest
        return found


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。value は計画期間の費用（円）、bound はその下界。
    make は (品目, 日) から作る量（個）への対応で、0の組は含まない。extra は緩めた量の合計、
    detail は緩めた量の内訳。
    """

    status: str
    value: float | None = None
    bound: float | None = None
    make: dict = field(default_factory=dict)
    extra: float | None = None
    detail: dict = field(default_factory=dict)
    seconds: float = 0.0


@cache
def environment():
    """画面出力を止めた Gurobi の環境を作り、使い回す。

    Returns
    -------
    gurobipy.Env
        開始済みの環境。
    """
    return gp.Env(params={"OutputFlag": 0, "Threads": 4})


def read_data(folder=ROOT):
    """入力ファイルを読む。

    Parameters
    ----------
    folder : pathlib.Path
        入力ファイルのあるフォルダ。

    Returns
    -------
    Data
        検査済みの入力。

    Raises
    ------
    ValueError
        入力に不備がある場合。
    """

    def rows(name):
        with open(folder / name, encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    items, bom, demand, capacity = (
        rows(f"{n}.csv") for n in ("items", "bom", "demand", "capacity")
    )
    days = json.loads((folder / "settings.json").read_text(encoding="utf-8")).get("days")
    if type(days) is not int or days < 1:
        raise ValueError("日数は、1以上の整数にしてください")
    try:
        data = Data(
            {
                r["item"]: Item(
                    r["stage"],
                    float(r["minutes"]),
                    float(r["setup_minutes"]),
                    float(r["setup_yen"]),
                    float(r["holding_yen"]),
                    int(r["start_pcs"]),
                    int(r["finish_pcs"]),
                    int(r["lot_pcs"]),
                )
                for r in items
            },
            {(r["part"], r["parent"]): int(r["pcs"]) for r in bom},
            {r["item"]: tuple(int(r[f"day{t + 1}"]) for t in range(days)) for r in demand},
            {r["stage"]: tuple(float(r[f"day{t + 1}"]) for t in range(days)) for r in capacity},
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"入力の項目が足りないか、値の形が違います: {error}") from error
    for table, kept in ((items, data.items), (bom, data.bom), (demand, data.demand)):
        if len(table) != len(kept):
            raise ValueError("同じ行が二つあります")
    check(data)
    return data


def check(data):
    """入力の不備を調べる。

    Parameters
    ----------
    data : Data
        入力。

    Raises
    ------
    ValueError
        品目がない、名前が食い違う、または範囲の外の値がある場合。
    """
    if not data.items or not data.capacity:
        raise ValueError("品目と工程は、一つ以上書いてください")
    if len({len(v) for v in (*data.demand.values(), *data.capacity.values())}) != 1:
        raise ValueError("日数がそろっていません")
    for name, v in data.items.items():
        if v.stage not in data.capacity:
            raise ValueError(f"{name}の工程（{v.stage}）の作業時間がありません")
        numbers = (v.setup_minutes, v.setup_yen, v.holding, v.start, v.finish)
        if v.minutes <= 0 or v.lot < 1 or min(numbers) < 0:
            raise ValueError(f"{name}の時間と箱の個数は正、ほかは0以上にしてください")
    names = {n for pair in data.bom for n in pair} | set(data.demand)
    if names - set(data.items):
        raise ValueError(f"品目にない名前があります: {'、'.join(sorted(names - set(data.items)))}")
    if min(data.bom.values(), default=1) < 1:
        raise ValueError("部品の個数は、1以上にしてください")
    if any(v < 0 for row in (*data.demand.values(), *data.capacity.values()) for v in row):
        raise ValueError("出荷量と作業時間は、0以上にしてください")
    if any(v > DAY_MINUTES for row in data.capacity.values() for v in row):
        raise ValueError("1日の作業時間は、1,440分までにしてください")
    _ = data.order


def solve(data, strong=True, relax=None, stage=None, fixed=None, limit_s=20, continuous=False):
    """段取りと保管の費用の合計が最小の、日ごとの生産量を求める。

    Parameters
    ----------
    data : Data
        入力。
    strong : bool
        True なら、施設配置定式化の変数と式を足す。答えは変わらず、下界が上がる。
    relax : str, optional
        緩める条件。RELAX のどれか。指定すると、費用ではなく、緩める量の合計を最小にする。
    stage : str, optional
        この工程の品目だけを決める。まだ決めていない工程の都合は考えない。
    fixed : dict, optional
        stage を使うときの、先に決めた品目の生産量。(品目, 日) から個数への対応。
    limit_s : float
        求解の制限時間（秒）。
    continuous : bool
        True なら、整数の条件をすべて外して解く。value は下界になる。

    Returns
    -------
    Result
        求解の結果。
    """
    items, days = data.items, range(data.days)
    # 工程ごとに決めるときは、決めた工程と、今の工程だけに、在庫と時間の式を書く。
    known = {p for p, _ in fixed} if fixed else set()
    now = [p for p in items if stage is None or items[p].stage == stage]
    active = [p for p in items if p in known or p in now]
    fixed = fixed or {}
    whole, binary = (GRB.CONTINUOUS,) * 2 if continuous else (GRB.INTEGER, GRB.BINARY)
    with gp.Model(env=environment()) as model:
        model.Params.TimeLimit = limit_s
        model.Params.MIPGap = 1e-4
        boxes = model.addVars(now, days, vtype=whole)
        setup = model.addVars(now, days, vtype=binary)
        stock = model.addVars(active, days)
        over = model.addVars(data.capacity, days, ub=DAY_MINUTES if relax == RELAX[0] else 0)
        cut = model.addVars(data.demand, days, vtype=whole)
        bought = model.addVars(items, days, vtype=whole)
        for p, t in cut:
            cut[p, t].UB = data.demand[p][t] if relax == RELAX[1] else 0
        parts = {p for p, _ in data.bom}
        for p, t in bought:
            bought[p, t].UB = GRB.INFINITY if relax == RELAX[2] and p in parts else 0

        def make(p, t):
            return items[p].lot * boxes[p, t] if p in now else fixed.get((p, t), 0)

        def used(p, t):
            return gp.quicksum(n * make(q, t) for q, n in data.parents(p).items() if q in active)

        for p, v in items.items():
            for t in days:
                before = stock[p, t - 1] if t and p in active else v.start
                if p in parts and (p in active or t == 0):
                    # 今日使う部品は、前の日までにできている分。
                    model.addConstr(used(p, t) <= before)
                if p not in active:
                    continue
                out = data.shipped(p, t) - (cut[p, t] if p in data.demand else 0)
                model.addConstr(
                    before + make(p, t) + bought[p, t] == out + used(p, t) + stock[p, t]
                )
            if p in active:
                stock[p, data.days - 1].LB = v.finish
        for p in now:
            v = items[p]
            for t in days:
                room = data.capacity[v.stage][t] if relax != RELAX[0] else DAY_MINUTES
                most = max(0, int((room - v.setup_minutes) / v.minutes / v.lot + 1e-9))
                model.addConstr(boxes[p, t] <= most * setup[p, t])
        for k, room in data.capacity.items():
            here = [p for p in now if items[p].stage == k]
            if not here:
                continue
            for t in days:
                work = gp.quicksum(
                    items[p].minutes * make(p, t) + items[p].setup_minutes * setup[p, t]
                    for p in here
                )
                model.addConstr(work <= room[t] + over[k, t])
                model.addConstr(work <= DAY_MINUTES)
        if strong and relax in (None, RELAX[0]):
            _strengthen(model, data, now, make, setup)
        if relax:
            amount = {RELAX[0]: over, RELAX[1]: cut, RELAX[2]: bought}[relax]
            goal = amount.sum()
        else:
            goal = gp.quicksum(
                items[p].setup_yen * setup[p, t] + items[p].holding * stock[p, t]
                for p in now
                for t in days
            )
        model.setObjective(goal)
        model.optimize()
        if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
            return Result("実行不能", seconds=model.Runtime)
        if not model.SolCount:
            return Result("打切り", seconds=model.Runtime)
        if continuous:
            return Result("最適", model.ObjVal, model.ObjVal, seconds=model.Runtime)
        lots = {(p, t): items[p].lot * round(b.X) for (p, t), b in boxes.items()}
        detail = {}
        if relax:
            detail = {key: v.X for key, v in amount.items() if v.X > 1e-6}
        return Result(
            "最適" if model.Status == GRB.OPTIMAL else "打切り",
            model.ObjVal,
            model.ObjBound,
            {key: n for key, n in (fixed | lots).items() if n},
            model.ObjVal if relax else None,
            detail,
            model.Runtime,
        )


def _strengthen(model, data, now, make, setup):
    """施設配置定式化の変数と式を足す。

    X[s, t] は、t 日目までに要る分のうち、s 日目に作る量。どの日の分も、段取りをした日にしか
    作れない（X[s, t] <= 必要な量 × 段取りの0-1変数）。部品の必要な量は、製品の需要から計算する。
    """
    days = range(data.days)
    net = data.net()
    for p in now:
        serves = defaultdict(list)
        for t in days:
            need = net[p][t]
            if not need:
                continue
            parts = model.addVars(t + 1)
            model.addConstr(parts.sum() == need)
            for s, v in parts.items():
                model.addConstr(v <= need * setup[p, s])
                serves[s].append(v)
        for s, v in serves.items():
            model.addConstr(gp.quicksum(v) <= make(p, s))


def stagewise(data, limit_s=20):
    """今のやり方。組立から順に、工程ごとに、自分の費用だけを最小にして決める。

    Parameters
    ----------
    data : Data
        入力。
    limit_s : float
        工程一つあたりの制限時間（秒）。

    Returns
    -------
    tuple
        (品目, 日) から個数への対応と、計画が立たなかった工程の名前。立ったときは None。
    """
    stages = list(dict.fromkeys(data.items[p].stage for p in data.order))
    fixed = {}
    for stage in stages:
        found = solve(data, stage=stage, fixed=fixed, limit_s=limit_s)
        if not found.make and found.status != "最適":
            return fixed, stage
        fixed = found.make
    return fixed, None


def audit(data, make, bought=None):
    """計画を、モデルを使わずに、1日ずつ進めて確かめる。

    Parameters
    ----------
    data : Data
        入力。
    make : dict
        (品目, 日) から作る量（個）への対応。
    bought : dict, optional
        (品目, 日) から外で買う量（個）への対応。作った分と同じ日に届く。

    Returns
    -------
    dict
        setup（段取りの費用）、holding（保管の費用）、value（合計、円）、stock（品目ごとの、日の終わりの
        在庫）、work（工程ごとの、日ごとの (生産の分, 段取りの分)）、problems（守れていない要望の一覧）。
    """
    stock = {p: v.start for p, v in data.items.items()}
    history = {p: [] for p in data.items}
    work = {k: [[0.0, 0.0] for _ in range(data.days)] for k in data.capacity}
    setup = holding = 0.0
    problems = []
    for t in range(data.days):
        today = {p: make.get((p, t), 0) for p in data.items}
        for (p, q), n in data.bom.items():
            stock[p] -= n * today[q]
        for p, left in stock.items():
            if left < 0:
                problems.append(f"{t + 1}日目に、{p}が{-left}個足りず、親を作れない")
        for p, amount in today.items():
            v = data.items[p]
            if amount < 0 or amount % v.lot:
                problems.append(f"{t + 1}日目の{p}が、箱単位でない")
            if amount:
                setup += v.setup_yen
                work[v.stage][t][0] += v.minutes * amount
                work[v.stage][t][1] += v.setup_minutes
            stock[p] += amount + (bought or {}).get((p, t), 0) - data.shipped(p, t)
            if stock[p] < 0:
                problems.append(f"{t + 1}日目に、{p}の出荷が{-stock[p]}個足りない")
            history[p].append(stock[p])
            holding += v.holding * max(stock[p], 0)
        for k, minutes in work.items():
            if sum(minutes[t]) > data.capacity[k][t] + 1e-6:
                problems.append(f"{t + 1}日目に、{k}の時間が足りない")
    for p, v in data.items.items():
        if stock[p] < v.finish:
            problems.append(f"最後の日に、{p}の在庫が{v.finish}個に届かない")
    return {
        "setup": setup,
        "holding": holding,
        "value": setup + holding,
        "stock": history,
        "work": work,
        "problems": problems,
    }
