"""荷物を中継するハブをどこに置き、各営業所がどのハブを使うかを決める。入口は solve。"""

import csv
import json
import math
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

ROOT = Path(__file__).resolve().parents[1]
RELAX = ("ハブを増やす", "使えるハブを増やす", "仕分け能力を増やす")
# 直線距離から、道のりを見積もる倍率。
DETOUR = 1.3


@dataclass(frozen=True)
class Office:
    """営業所。lat と lon は緯度と経度（度）、candidate はハブの候補か、
    capacity はハブにしたとき1日に受け入れられるかご台車の数、now は今のハブか。"""

    lat: float
    lon: float
    candidate: bool = False
    capacity: int = 0
    now: bool = False


@dataclass(frozen=True)
class Data:
    """入力データ。

    offices は営業所から Office への対応。flows は (出発, 到着) から1日のかご台車の数への対応。
    hubs は置くハブの数 p、links は一つの営業所が使えるハブの数 r。collect、trunk、deliver は、
    集荷、ハブの間、配達で、かご台車1台を1 km運ぶ費用（円）。
    """

    offices: dict
    flows: dict
    hubs: int
    links: int
    collect: float
    trunk: float
    deliver: float

    def candidates(self):
        """ハブの候補を返す。"""
        return [k for k, o in self.offices.items() if o.candidate]

    def distance(self, i, j):
        """営業所 i と j の間の道のり（km）を見積もる。"""
        return 0.0 if i == j else road_km(self.offices[i], self.offices[j])

    def sent(self, i):
        """営業所 i から1日に出すかご台車の数を返す。"""
        return sum(n for (a, _), n in self.flows.items() if a == i)

    def cost(self, i, j, k, m):
        """i から j へ、ハブ k、m の順に通るときの、1台あたりの費用（円）を返す。"""
        return (
            self.collect * self.distance(i, k)
            + self.trunk * self.distance(k, m)
            + self.deliver * self.distance(m, j)
        )


@dataclass(frozen=True)
class Result:
    """求解の結果。

    status は「最適」「実行不能」「打切り」。value は1日の費用（円）、bound はその下界。
    uses は営業所から使うハブへの対応、routes は (出発, 到着, 最初のハブ, 最後のハブ) から
    かご台車の数への対応。extra は緩めた場所と量の一覧。
    """

    status: str
    value: float | None = None
    bound: float | None = None
    uses: dict = field(default_factory=dict)
    routes: dict = field(default_factory=dict)
    extra: list = field(default_factory=list)
    seconds: float = 0.0

    def hubs(self):
        """置いたハブを返す。"""
        return sorted({k for used in self.uses.values() for k in used})


@cache
def environment():
    """画面出力を止めた Gurobi の環境を作り、使い回す。

    Returns
    -------
    gurobipy.Env
        開始済みの環境。
    """
    return gp.Env(params={"OutputFlag": 0, "Threads": 4})


def road_km(a, b):
    """2点の間の道のり（km）を、直線距離の1.3倍で見積もる。

    Parameters
    ----------
    a, b : Office
        緯度と経度を持つ点。

    Returns
    -------
    float
        道のり（km）。
    """
    p, q = math.radians(a.lat), math.radians(b.lat)
    dp, dl = q - p, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h)) * DETOUR


def read_offices(folder=ROOT):
    """営業所の表を読む。

    Parameters
    ----------
    folder : pathlib.Path
        入力ファイルのあるフォルダ。

    Returns
    -------
    dict
        営業所から Office への対応。

    Raises
    ------
    ValueError
        名前が重なるか、値の形が違う場合。
    """
    with open(folder / "offices.csv", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    flag = {"0": False, "1": True}
    try:
        offices = {
            r["office"]: Office(
                float(r["lat"]),
                float(r["lon"]),
                flag[r["candidate"]],
                int(r["capacity"]),
                flag[r["now"]],
            )
            for r in rows
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"営業所の表に、足りない項目か、形の違う値があります: {error}") from error
    if len(offices) != len(rows):
        raise ValueError("同じ名前の営業所があります")
    return offices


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
    offices = read_offices(folder)
    with open(folder / "flows.csv", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    try:
        flows = {(r["from"], r["to"]): int(r["cages"]) for r in rows}
        yen = settings["yen_per_km"]
        numbers = yen["collect"], yen["trunk"], yen["deliver"]
        data = Data(offices, flows, settings["hubs"], settings["links"], *numbers)
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"荷物か設定に、足りない項目か、形の違う値があります: {error}") from error
    if len(flows) != len(rows):
        raise ValueError("荷物の表に、同じ出発と到着の行があります")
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
        知らない営業所、範囲の外の値がある場合。
    """
    for (i, j), n in data.flows.items():
        if i == j or i not in data.offices or j not in data.offices:
            raise ValueError(f"荷物の行{i}→{j}は、違う営業所の名前を書いてください")
        if type(n) is not int or n < 0:
            raise ValueError(f"荷物の行{i}→{j}の数は、0以上の整数にしてください")
    if not data.flows:
        raise ValueError("荷物がありません")
    if any(o.capacity < 0 for o in data.offices.values()):
        raise ValueError("仕分け能力は、0以上にしてください")
    for value in (data.hubs, data.links):
        if type(value) is not int or value < 1:
            raise ValueError("ハブの数と、使えるハブの数は、1以上の整数にしてください")
    if not 0 <= data.trunk <= min(data.collect, data.deliver) < float("inf"):
        raise ValueError("ハブの間の費用は0以上で、集荷と配達の費用以下にしてください")


def solve(data, relax=None, form="compact", uses=None, relaxed=False, limit_s=30):
    """費用が最小の、ハブの置き方、使い分け、荷物の道順を求める。

    Parameters
    ----------
    data : Data
        入力。
    relax : str, optional
        緩める条件。RELAX のどれか。指定すると、費用ではなく、緩める量を最小にする。
    form : str
        "compact" は出発地ごとに流れをまとめた式、"paths" は荷物の道順ごとに変数を作る式。
    uses : dict, optional
        使うハブを決めておくとき、営業所からハブの並びへの対応。
    relaxed : bool
        True なら整数の条件を外し、下界だけを求める。
    limit_s : float
        求解の制限時間（秒）。

    Returns
    -------
    Result
        求解の結果。
    """
    more_hubs, more_links, more_room = (relax == name for name in RELAX)
    hubs = data.candidates()
    whole = GRB.CONTINUOUS if relaxed else GRB.INTEGER
    with gp.Model(env=environment()) as model:
        model.Params.TimeLimit = limit_s
        model.Params.MIPGap = 1e-6
        z = {(i, k): model.addVar(ub=1, vtype=whole) for i in data.offices for k in hubs}
        for (i, k), v in z.items() if uses else ():
            v.LB = v.UB = int(k in uses[i])
        extra = {}
        added = 0
        if more_hubs:
            added = extra["ハブ"] = model.addVar(vtype=GRB.INTEGER)
        model.addConstr(gp.quicksum(z[k, k] for k in hubs) == data.hubs + added)
        added = 0
        if more_links:
            added = extra["使えるハブ"] = model.addVar(vtype=GRB.INTEGER)
        for i in data.offices:
            model.addConstr(gp.quicksum(z[i, k] for k in hubs) <= data.links + added)
            for k in hubs:
                if i != k:
                    model.addConstr(z[i, k] <= z[k, k])
        build = by_origin if form == "compact" else by_path
        goal, received, routes = build(data, model, z, hubs, whole)
        for k in hubs:
            room = 0
            if more_room:
                room = extra[k] = model.addVar(vtype=GRB.INTEGER)
                model.addConstr(room <= sum(data.flows.values()) * z[k, k])
            model.addConstr(received[k] <= data.offices[k].capacity * z[k, k] + room)
        model.setObjective(gp.quicksum(extra.values()) if relax else goal)
        model.optimize()
        if model.Status == GRB.INFEASIBLE:
            return Result("実行不能", seconds=model.Runtime)
        if not model.SolCount:
            return Result("打切り", seconds=model.Runtime)
        paths = {} if relaxed or relax else routes()
        ends = {(i, k) for i, _, k, _ in paths} | {(j, m) for _, j, _, m in paths}
        chosen = {
            i: tuple(k for k in hubs if z[i, k].X > 0.5 and (i == k or relax or (i, k) in ends))
            for i in data.offices
        }
        return Result(
            "最適" if model.Status == GRB.OPTIMAL else "打切り",
            model.ObjVal,
            model.ObjVal if relaxed else model.ObjBound,
            {} if relaxed else chosen,
            paths,
            [(name, round(v.X)) for name, v in extra.items() if v.X > 0.5],
            model.Runtime,
        )


def by_origin(data, model, z, hubs, kind):
    """出発地ごとに流れをまとめた、変数の少ない式を作る。

    Parameters
    ----------
    data : Data
        入力。
    model : gurobipy.Model
        加える先。
    z : dict
        (営業所, ハブ) から、使うかどうかの変数への対応。
    hubs : list of str
        ハブの候補。
    kind : str
        荷物の量の変数の種類。

    Returns
    -------
    tuple
        費用、ハブごとの受け入れ量、道順を取り出す関数。
    """
    goal, received = gp.LinExpr(), {k: gp.LinExpr() for k in hubs}
    pickup, trunk, drop = {}, {}, {}
    for i in data.offices:
        total = data.sent(i)
        ends = [j for j in data.offices if data.flows.get((i, j))]
        for k in hubs:
            v = pickup[i, k] = model.addVar(vtype=kind)
            model.addConstr(v <= total * z[i, k])
            goal += data.collect * data.distance(i, k) * v
            received[k] += v
            for m in hubs:
                if m != k:
                    v = trunk[i, k, m] = model.addVar(vtype=kind)
                    goal += data.trunk * data.distance(k, m) * v
            for j in ends:
                v = drop[i, k, j] = model.addVar(vtype=kind)
                goal += data.deliver * data.distance(k, j) * v
                model.addConstr(v <= data.flows[i, j] * z[j, k])
        model.addConstr(gp.quicksum(pickup[i, k] for k in hubs) == total)
        for j in ends:
            model.addConstr(gp.quicksum(drop[i, k, j] for k in hubs) == data.flows[i, j])
        for k in hubs:
            others = [m for m in hubs if m != k]
            model.addConstr(
                pickup[i, k] + gp.quicksum(trunk[i, m, k] for m in others)
                == gp.quicksum(trunk[i, k, m] for m in others)
                + gp.quicksum(drop[i, k, j] for j in ends)
            )

    def routes():
        """出発地ごとの流れを、荷物ごとの道順に分ける。途中のハブは飛ばして、両端だけを残す。"""
        found = Counter()
        for i in data.offices:
            left = {(k, m): round(v.X) for (a, k, m), v in trunk.items() if a == i}
            need = {(m, j): round(v.X) for (a, m, j), v in drop.items() if a == i}
            for k in hubs:
                supply = round(pickup[i, k].X)
                while supply:
                    path, j = chain(k, left, need)
                    legs = list(pairwise(path))
                    amount = min([supply, need[path[-1], j], *(left[leg] for leg in legs)])
                    for leg in legs:
                        left[leg] -= amount
                    need[path[-1], j] -= amount
                    supply -= amount
                    found[i, j, k, path[-1]] += amount
        return dict(found)

    return goal, received, routes


def chain(start, left, need):
    """ハブ start から、残りの流れをたどり、届け先のあるハブまでの道を探す。

    Parameters
    ----------
    start : str
        最初のハブ。
    left : dict
        (ハブ, ハブ) から、まだ割り当てていない流れの量への対応。
    need : dict
        (ハブ, 届け先) から、まだ割り当てていない量への対応。

    Returns
    -------
    tuple
        通るハブの並びと、届け先。
    """
    waiting, seen = [(start,)], {start}
    for path in waiting:
        for (m, j), n in need.items():
            if m == path[-1] and n:
                return path, j
        for (k, m), n in left.items():
            if k == path[-1] and n and m not in seen:
                seen.add(m)
                waiting.append((*path, m))
    raise RuntimeError("流れを道順に分けられません")


def by_path(data, model, z, hubs, kind):
    """荷物の道順ごとに変数を作る、基本の式を作る。引数と戻り値は by_origin と同じ。"""
    goal, received = gp.LinExpr(), {k: gp.LinExpr() for k in hubs}
    flow = {}
    for (i, j), n in data.flows.items():
        if not n:
            continue
        for k in hubs:
            for m in hubs:
                v = flow[i, j, k, m] = model.addVar(vtype=kind)
                goal += data.cost(i, j, k, m) * v
                received[k] += v
        model.addConstr(gp.quicksum(flow[i, j, k, m] for k in hubs for m in hubs) == n)
        for k in hubs:
            model.addConstr(gp.quicksum(flow[i, j, k, m] for m in hubs) <= n * z[i, k])
            model.addConstr(gp.quicksum(flow[i, j, m, k] for m in hubs) <= n * z[j, k])
    return goal, received, lambda: {key: round(v.X) for key, v in flow.items() if v.X > 0.5}


def current_rule(data):
    """今のハブのまま、どの営業所も一番近いハブだけを使う。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple
        営業所から使うハブへの対応と、荷物の道順。
    """
    hubs = [k for k, o in data.offices.items() if o.now]
    near = {i: min(hubs, key=lambda k: data.distance(i, k)) for i in data.offices}
    routes = {(i, j, near[i], near[j]): n for (i, j), n in data.flows.items() if n}
    return {i: (k,) for i, k in near.items()}, routes


def audit(data, uses, routes):
    """ハブと道順を、モデルを使わずに要望と照らし合わせる。

    Parameters
    ----------
    data : Data
        入力。
    uses : dict
        営業所から、使うハブへの対応。
    routes : dict
        (出発, 到着, 最初のハブ, 最後のハブ) から、かご台車の数への対応。

    Returns
    -------
    dict
        value（1日の費用、円）、collect・trunk・deliver（内訳）、received（ハブごとの受け入れ数）、
        problems（守れていない要望の一覧）。
    """
    got, received, parts, problems = Counter(), Counter(), Counter(), []
    for (i, j, k, m), n in routes.items():
        got[i, j] += n
        received[k] += n
        parts["collect"] += n * data.collect * data.distance(i, k)
        parts["trunk"] += n * data.trunk * data.distance(k, m)
        parts["deliver"] += n * data.deliver * data.distance(m, j)
        if n != int(n) or n < 0:
            problems.append(f"{i}→{j}の台数が整数でない")
        if k not in uses[i] or m not in uses[j]:
            problems.append(f"{i}→{j}が、使わないはずのハブを通る")
    for pair, n in data.flows.items():
        if got[pair] != n:
            problems.append(f"{'→'.join(pair)}が{n}台のうち{got[pair]}台")
    hubs = {k for used in uses.values() for k in used}
    if len(hubs) != data.hubs:
        problems.append(f"ハブが{len(hubs)}か所")
    for k in hubs:
        if not data.offices[k].candidate:
            problems.append(f"{k}は、ハブの候補ではない")
        if k not in uses[k]:
            problems.append(f"ハブの{k}が、自分のハブを使っていない")
        if received[k] > data.offices[k].capacity:
            problems.append(f"{k}が{received[k]}台で、能力を超える")
    for i, used in uses.items():
        if len(used) > data.links:
            problems.append(f"{i}が、ハブを{len(used)}か所使う")
    return {
        "value": sum(parts.values()),
        "collect": parts["collect"],
        "trunk": parts["trunk"],
        "deliver": parts["deliver"],
        "received": {k: received[k] for k in sorted(hubs)},
        "problems": problems,
    }
