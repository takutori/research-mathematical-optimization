"""24V電源の渡り配線を、容量制約付き有向最小木として Gurobi で解く。"""

import csv
import heapq
import json
import math
from dataclasses import dataclass, fields
from functools import cache
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
GOALS = ("費用", "見送り")


@dataclass(frozen=True)
class Device:
    """電源を受ける機器。位置は m、電流は A。

    out_ports は、この機器の先へ渡せるケーブルの本数。0なら末端にしか置けない。
    """

    id: str
    kind: str
    x_m: int
    y_m: int
    current_a: float
    out_ports: int


@dataclass(frozen=True)
class Settings:
    """配線の条件。値の意味と単位は problem_statement.md の表に従う。"""

    cabinet_x_m: int
    cabinet_y_m: int
    cabinet_ports: int
    max_current_a: float
    max_drop_v: float
    ohm_per_km: float
    cable_kyen_per_m: int
    connect_kyen: int
    aisle_y_m: int
    aisle_extra_m: int
    aisle_extra_kyen: int


@dataclass(frozen=True)
class Arc:
    """配線の候補。点0は制御盤、点 i は i 番目の機器。cap_a は流せる電流の上限。"""

    tail: int
    head: int
    length_m: int
    cost_kyen: int
    cap_a: float


@dataclass(frozen=True)
class Result:
    """求解の結果。費用は千円、時間は秒。

    bound は目的関数の下界で、目的が「見送り」なら台数。
    """

    status: str
    cost_kyen: int | None
    bound: float | None
    seconds: float
    parent: dict[int, int]


@cache
def environment():
    """画面出力を止めた Gurobi の環境を作り、使い回す。

    Returns
    -------
    gurobipy.Env
        開始済みの環境。
    """
    return gp.Env(params={"OutputFlag": 0})


def read_data(folder=ROOT):
    """機器の一覧と配線の条件を読み、不備を拒む。

    Parameters
    ----------
    folder : Path
        devices.csv と settings.json のあるフォルダ。

    Returns
    -------
    tuple of (list of Device, Settings)
        機器と条件。

    Raises
    ------
    ValueError
        欠損、数値でない値、重複、範囲外の値がある場合。
    """
    devices = []
    with (folder / "devices.csv").open(encoding="utf-8-sig", newline="") as source:
        for line, row in enumerate(csv.DictReader(source), 2):
            values = {}
            for field in fields(Device):
                text = (row.get(field.name) or "").strip()
                try:
                    values[field.name] = field.type(text)
                except ValueError:
                    text = ""
                if not text:
                    raise ValueError(
                        f"devices.csvの{line}行目の{field.name}が正しくありません"
                    )
            devices.append(Device(**values))
    raw = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    names = {f.name for f in fields(Settings)}
    if set(raw) != names:
        raise ValueError(f"settings.jsonの項目が違います: {sorted(set(raw) ^ names)}")
    settings = Settings(**raw)
    check(devices, settings)
    return devices, settings


def check(devices, settings):
    """入力の範囲と重複を調べる。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。

    Raises
    ------
    ValueError
        機器がない、ID が重複する、値が範囲外、通路の中心に機器がある場合。
    """
    if not devices or len({d.id for d in devices}) < len(devices):
        raise ValueError("機器がないか、IDが重複しています")
    for d in devices:
        if not (math.isfinite(d.current_a) and d.current_a > 0) or d.out_ports < 0:
            raise ValueError(f"{d.id}の電流または渡り出力の数が範囲外です")
        if d.y_m == settings.aisle_y_m:
            raise ValueError(f"{d.id}が通路の中にあります")
    if any(
        not math.isfinite(v) or v < 0
        for k, v in vars(settings).items()
        if not k.startswith("cabinet_x") and not k.startswith("cabinet_y")
    ):
        raise ValueError("settings.jsonに負の値か、数値でない値があります")
    if min(settings.max_current_a, settings.max_drop_v, settings.ohm_per_km) <= 0:
        raise ValueError("電流、電圧降下、抵抗は正の値にしてください")


def drop_rate(settings):
    """電流1A、長さ1mあたりの電圧降下を、往復2本分で求める。

    Parameters
    ----------
    settings : Settings
        条件。

    Returns
    -------
    float
        電圧降下（V/(A·m)）。
    """
    return 2 * settings.ohm_per_km / 1000


def measure(devices, settings, tail, head):
    """二点間のケーブルの長さと費用を求める。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。
    tail : int
        送る側の点。0は制御盤。
    head : int
        受ける側の点。1以上。

    Returns
    -------
    tuple of (int, int)
        長さ（m）と費用（千円）。

    Notes
    -----
    ケーブルは壁や架台に沿って縦横に通す。通路を越えるときは頭上を通すので、
    長さと高所作業の費用を足す。
    """
    here = (
        (devices[tail - 1].x_m, devices[tail - 1].y_m)
        if tail
        else (settings.cabinet_x_m, settings.cabinet_y_m)
    )
    there = devices[head - 1].x_m, devices[head - 1].y_m
    crossing = (here[1] < settings.aisle_y_m) != (there[1] < settings.aisle_y_m)
    length = abs(here[0] - there[0]) + abs(here[1] - there[1])
    length += crossing * settings.aisle_extra_m
    cost = settings.connect_kyen + settings.cable_kyen_per_m * length
    return length, cost + crossing * settings.aisle_extra_kyen


def build_arcs(devices, settings, tight=True):
    """使える可能性のある配線の候補を作る。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。
    tight : bool
        True なら、電圧降下から決まる電流の上限も cap_a に反映する。

    Returns
    -------
    list of Arc
        候補。上流の機器の分を足すと電流か電圧降下の上限を超えるものは除く。
        tight が False なら、電圧降下による除外はしない。
    """
    n, rate = len(devices), drop_rate(settings)
    need = [0.0, *(d.current_a for d in devices)]
    ports = [settings.cabinet_ports, *(d.out_ports for d in devices)]
    size = {
        (i, j): measure(devices, settings, i, j)
        for i in range(n + 1)
        for j in range(1, n + 1)
        if i != j and ports[i]
    }
    # 制御盤から各点までの最短の長さ。電圧降下の下界に使う。
    reach = {0: 0}
    queue, done = [(0, 0)], set()
    while queue:
        far, i = heapq.heappop(queue)
        if i in done:
            continue
        done.add(i)
        for j in range(1, n + 1):
            if (i, j) in size and far + size[i, j][0] < reach.get(j, math.inf):
                reach[j] = far + size[i, j][0]
                heapq.heappush(queue, (reach[j], j))
    result = []
    for (i, j), (length, cost) in size.items():
        if i not in reach:
            continue
        cap = settings.max_current_a - need[i]
        if tight:
            total = rate * (reach[i] + length)
            room = settings.max_drop_v - rate * reach[i] * need[i]
            cap = min(cap, room / total) if total else cap
        if cap >= need[j] - 1e-9:
            result.append(Arc(i, j, length, cost, cap))
    return result


def build_model(devices, settings, goal="費用", tight=True, linear=False):
    """配線の選択と電流を変数とする混合整数線形計画を作る。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。
    goal : str
        「費用」は総費用を最小化する。「見送り」は、接続しない機器の数を最小化
        する。
    tight : bool
        True なら、係数を小さくした式と、電流の下限の式を使う。
    linear : bool
        True なら、0-1変数を0以上1以下の実数に緩める。

    Returns
    -------
    tuple of (gurobipy.Model, dict, list of Arc)
        モデル、枝の (始点, 終点) から変数への対応、枝。
    """
    if goal not in GOALS:
        raise ValueError(f"目的は{GOALS}から選びます")
    arcs = build_arcs(devices, settings, tight)
    n, rate = len(devices), drop_rate(settings)
    need = [0.0, *(d.current_a for d in devices)]
    model = gp.Model(env=environment())
    kind = GRB.CONTINUOUS if linear else GRB.BINARY
    keys = [(a.tail, a.head) for a in arcs]
    x = model.addVars(keys, ub=1, vtype=kind, name="x")
    y = model.addVars(keys, name="y")
    v = model.addVars(range(1, n + 1), ub=settings.max_drop_v, name="v")
    for j in range(1, n + 1):
        served = x.sum("*", j)
        if goal == "見送り":
            model.addConstr(served <= 1, f"in_{j}")
        else:
            model.addConstr(served == 1, f"in_{j}")
        model.addConstr(y.sum("*", j) - y.sum(j, "*") == need[j] * served, f"flow_{j}")
        # 接続しない機器の先へは渡せない。
        ports = devices[j - 1].out_ports
        if ports:
            model.addConstr(x.sum(j, "*") <= ports * served, f"out_{j}")
    model.addConstr(x.sum(0, "*") <= settings.cabinet_ports, "out_0")
    big = settings.max_drop_v
    for a in arcs:
        i, j = a.tail, a.head
        model.addConstr(y[i, j] <= a.cap_a * x[i, j], f"cap_{i}_{j}")
        if tight:
            model.addConstr(y[i, j] >= need[j] * x[i, j], f"low_{i}_{j}")
        fall = rate * a.length_m * y[i, j]
        if i:
            model.addConstr(v[j] >= v[i] + fall - big * (1 - x[i, j]), f"v_{i}_{j}")
        else:
            model.addConstr(v[j] >= fall, f"v_{i}_{j}")
    cost = gp.quicksum(a.cost_kyen * x[a.tail, a.head] for a in arcs)
    if goal == "費用":
        model.setObjective(cost)
    else:
        model.setObjective(n - x.sum())
    return model, x, arcs


def solve(
    devices, settings, goal="費用", time_limit_s=15, tight=True, first=False
):
    """上限を守る最小費用の配線を求める。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。
    goal : str
        build_model の goal。
    time_limit_s : float
        Gurobi の制限時間（秒）。
    tight : bool
        係数を小さくした式を使うか。
    first : bool
        True なら、上限を守る案を一つ見つけた時点で止まる。

    Returns
    -------
    Result
        status は「最適」「実行不能」「打切り」。parent は、機器の番号から
        送る側の番号への対応。「打切り」では、見つかった中で最良の案を返す。

    Notes
    -----
    費用も台数も整数なので、上界と下界の差が1未満になれば最適と分かる。
    """
    model, x, arcs = build_model(devices, settings, goal, tight)
    model.Params.TimeLimit = time_limit_s
    model.Params.MIPGap = 0
    model.Params.MIPGapAbs = 0.99
    if first:
        model.Params.SolutionLimit = 1
    model.optimize()
    if model.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return Result("実行不能", None, None, model.Runtime, {})
    status = "最適" if model.Status == GRB.OPTIMAL else "打切り"
    if not model.SolCount:
        return Result(status, None, model.ObjBound, model.Runtime, {})
    chosen = [a for a in arcs if x[a.tail, a.head].X > 0.5]
    return Result(
        status,
        sum(a.cost_kyen for a in chosen),
        model.ObjBound,
        model.Runtime,
        {a.head: a.tail for a in chosen},
    )


def audit(devices, settings, parent):
    """配線をたどり、費用・電流・電圧降下をモデルを使わずに計算する。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。
    parent : dict of int to int
        機器の番号から、送る側の番号への対応。

    Returns
    -------
    dict
        cost_kyen、枝ごとの電流 current_a、機器ごとの電圧降下 drop_v、系統の
        番号 branch、未接続の機器 missing、違反の一覧 problems。

    Raises
    ------
    ValueError
        制御盤につながらない機器の組（閉路）がある場合。
    """
    current = {j: 0.0 for j in parent}
    branch = {}
    for j in parent:
        i, passed = j, []
        while i:
            if i in passed or i not in parent:
                raise ValueError(f"{devices[j - 1].id}が制御盤につながっていません")
            passed.append(i)
            current[i] += devices[j - 1].current_a
            i = parent[i]
        branch[j] = passed[-1]
    drop = {0: 0.0}

    def fall(j):
        if j not in drop:
            i = parent[j]
            length = measure(devices, settings, i, j)[0]
            drop[j] = fall(i) + drop_rate(settings) * length * current[j]
        return drop[j]

    for j in parent:
        fall(j)
    problems = []
    children = [list(parent.values()).count(i) for i in range(len(devices) + 1)]
    if children[0] > settings.cabinet_ports:
        problems.append("制御盤の出力口")
    for j, d in enumerate(devices, 1):
        if children[j] > d.out_ports:
            problems.append(f"{d.id}の渡り出力")
        if current.get(j, 0) > settings.max_current_a + 1e-6:
            problems.append(f"{d.id}の手前の電流")
        if drop.get(j, 0) > settings.max_drop_v + 1e-6:
            problems.append(f"{d.id}の電圧降下")
    return {
        "cost_kyen": sum(measure(devices, settings, i, j)[1] for j, i in parent.items()),
        "current_a": current,
        "drop_v": {j: drop[j] for j in parent},
        "branch": branch,
        "missing": [j for j in range(1, len(devices) + 1) if j not in parent],
        "problems": problems,
    }
