"""計画が立たないときに、原因と、条件ごとの最小の緩和量を求める。"""

from dataclasses import dataclass, field, replace

from .solver import SINK, SOURCE, Arc, build_network, min_cost_flow

# 名前: (対象の枝の種類, 変え方, 単位)
RELAX = {
    "残業を増やす": (("残業生産",), "上限", "ロット"),
    "外部倉庫を広げる": (("外部倉庫",), "上限", "ロット・週"),
    "幹線輸送の枠を増やす": (("幹線輸送",), "上限", "ロット"),
    "地域配送の枠を増やす": (("地域配送",), "上限", "ロット"),
    "残業・倉庫・輸送枠を組み合わせて増やす": (
        ("残業生産", "外部倉庫", "幹線輸送", "地域配送"),
        "上限",
        "（のべの量）",
    ),
    "安全在庫と期末在庫を下げる": (("自社倉庫",), "下限", "ロット・週"),
    "最低生産を下げる": (("通常生産", "残業生産"), "下限", "ロット"),
    "納期を遅らせる": ((), "納期", "ロット・週"),
    "出荷を断る": ((), "欠品", "ロット"),
}


@dataclass(frozen=True)
class Cause:
    """足りない理由。

    lots は最小の不足量。group は不足に関わる (地域または倉庫, 週)。needed は group で
    必要な量、available は group へ届けられる量の上限。limits は、枝の種類から
    「上限まで使っている量」への対応。needed - available = lots が成り立つ。
    """

    lots: int
    group: tuple = ()
    needed: int = 0
    available: int = 0
    limits: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Need:
    """一つの条件だけを緩めるときの最小の量。

    lots が None なら、その条件だけでは解決しない。where は (名前, 週, 量)。
    cost_kyen は、緩和量を最小にした中での最小費用。
    """

    lots: int | None
    where: tuple = ()
    cost_kyen: int | None = None


@dataclass(frozen=True)
class Diagnosis:
    """計画が立たない原因と対応。surplus は作りすぎて行き場のない量。"""

    cause: Cause
    surplus: int
    need: dict

    def message(self):
        """利用者に返す文を作る。

        Returns
        -------
        str
            原因と、選べる対応。
        """
        lines = ["すべての条件を守る計画はありません。"]
        if self.cause.lots:
            regions = [week for _, week in self.cause.group]
            limits = "、".join(f"{k} {v}" for k, v in self.cause.limits.items())
            lines.append(
                f"原因: 第{min(regions)}〜{max(regions)}週に関わる必要量{self.cause.needed}ロットに対し、"
                f"届けられるのは{self.cause.available}ロット。{self.cause.lots}ロット足りません。"
            )
            lines.append(f"上限まで使っているもの（ロット）: {limits}")
        if self.surplus:
            lines.append(f"原因: {self.surplus}ロットの在庫や最低生産の分に、行き場がありません。")
        lines.append("次のどれか一つの対応で計画が立ちます。")
        for name, need in self.need.items():
            if need.lots is not None:
                parts = sorted(need.where, key=lambda item: -item[2])
                spots = "、".join(f"{p} 第{t}週 {x}" for p, t, x in parts[:3])
                rest = f" ほか{len(parts) - 3}か所" if len(parts) > 3 else ""
                lines.append(f"・{name}: 合計{need.lots}{RELAX[name][2]}（{spots}{rest}）")
        failed = [name for name, need in self.need.items() if need.lots is None]
        if failed:
            lines.append(f"それだけでは解決しないもの: {'、'.join(failed)}")
        return "\n".join(lines)


def find_cause(data):
    """不足と余りの最小量を求め、双対変数から不足の原因を読み取る。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of (Cause, int)
        不足の原因と、余りの量。

    Notes
    -----
    不足した点に1ロット届けるのに不足の枝が要るなら、その点の双対変数は1になる。
    双対変数が1の点の集合を S とすると、強双対性から、余りがないとき
    不足量 = S の必要量 - (S に入る枝の上限の和) + (S から出る枝の下限の和)
    となる。右辺はどの集合でも不足量の下界なので、S が不足の証拠になる。
    """
    arcs, need = build_network(data)
    arcs = [replace(a, cost=0) for a in arcs]
    count = len(arcs)
    big = -need[SOURCE]
    ends = [n for n in need if n not in (SOURCE, SINK)]
    plants = set(data.regular_kyen)
    for name, t in ends:
        if name not in plants:
            arcs.append(Arc(SOURCE, (name, t), 0, big, 1, "不足", name, t))
        if name not in data.regions:
            arcs.append(Arc((name, t), SINK, 0, big, 1, "余り", name, t))
    found = min_cost_flow(arcs, need)
    lots = sum(x for a, x in zip(arcs, found.flow, strict=True) if a.kind == "不足")
    surplus = sum(x for a, x in zip(arcs, found.flow, strict=True) if a.kind == "余り")
    if not lots:
        return Cause(0), surplus
    group = {n for n in ends if found.price[n] - found.price[SOURCE] > 0.5}
    into = [a for a in arcs[:count] if a.head in group and a.tail not in group]
    out = [a for a in arcs[:count] if a.tail in group and a.head not in group]
    needed = sum(need[n] for n in group) + sum(a.lower for a in out)
    limits = {}
    for a in into:
        if a.upper:
            limits[a.kind] = limits.get(a.kind, 0) + a.upper
    shown = tuple(sorted((n for n in group if n[0] not in plants), key=lambda n: (n[1], n[0])))
    return Cause(lots, shown, needed, sum(a.upper for a in into), limits), surplus


def least(data, name):
    """一つの条件だけを緩めるときの最小の合計量を求める。

    Parameters
    ----------
    data : Data
        計画が立たないと分かっている入力。
    name : str
        RELAX の名前。

    Returns
    -------
    Need
        最小の量と場所。

    Notes
    -----
    緩める分を別の枝として加え、1ロットに大きな費用 big を付ける。big を
    (点の数)×(費用の最大値) より大きくすると、緩和量の合計が最小になる。
    緩和量が最小でなければ、それを1以上減らす単純閉路があり、閉路上のほかの費用の
    増加は big より小さいので、全体の費用も下がってしまうからである。
    """
    kinds, way, _ = RELAX[name]
    arcs, need = build_network(data)
    amount = -need[SOURCE]
    big = 1 + len(need) * max(a.cost for a in arcs)
    base, extra = [], []
    for a in arcs:
        if way == "下限" and a.kind in kinds and a.lower:
            # 下限までの分を使うほど得にする。使わなかった分が緩和量になる。
            extra.append(replace(a, lower=0, upper=a.lower, cost=a.cost - big))
            base.append(replace(a, lower=0, upper=a.upper - a.lower))
        else:
            base.append(a)
            if way == "上限" and a.kind in kinds:
                extra.append(replace(a, lower=0, upper=amount, cost=a.cost + big))
    if way == "納期":
        extra = [
            Arc((r, t + 1), (r, t), 0, amount, big, name, r, t)
            for r, t in data.demand
            if (r, t + 1) in data.demand
        ]
    if way == "欠品":
        extra = [Arc(SOURCE, (r, t), 0, amount, big, name, r, t) for r, t in data.demand]
    found = min_cost_flow(base + extra, need)
    if found.status != "最適":
        return Need(None)
    flow = found.flow[len(base) :]
    moved = [a.upper - x if way == "下限" else x for a, x in zip(extra, flow, strict=True)]
    fixed = big * sum(a.upper for a in extra) if way == "下限" else 0
    lots = sum(moved)
    return Need(
        lots,
        tuple((a.place, a.week, x) for a, x in zip(extra, moved, strict=True) if x),
        found.cost_kyen + fixed - big * lots,
    )


def diagnose(data):
    """原因と、条件ごとの最小の緩和量を求める。

    Parameters
    ----------
    data : Data
        計画が立たないと分かっている入力。

    Returns
    -------
    Diagnosis
        原因と対応。
    """
    cause, surplus = find_cause(data)
    return Diagnosis(cause, surplus, {name: least(data, name) for name in RELAX})
