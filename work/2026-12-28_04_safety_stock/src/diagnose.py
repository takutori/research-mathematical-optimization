"""要望を守る在庫の持ち方がないときの、原因と最小の対応量を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, solve

UNITS = dict(zip(RELAX, ("リットル", "か所", "日", "か所"), strict=True))


@dataclass(frozen=True)
class Report:
    """診断の結果。causes は原因の説明の一覧。needs は対応から (合計の量, 内訳) への対応で、
    その対応だけでは解決しないとき None、時間内に確定しないとき「未確定」。"""

    causes: list
    needs: dict

    def message(self):
        """担当者に返す文を作る。"""
        lines = ["要望をすべて守る在庫の持ち方はありません。"]
        lines += [f"原因: {text}" for text in self.causes]
        works = {k: v for k, v in self.needs.items() if v and v != "未確定"}
        if works:
            lines.append("次のどれか一つの対応で、計画が立ちます。")
        for name, (amount, detail) in works.items():
            places = "" if name in RELAX[1:3] else f"（{'、'.join(n for n, _ in detail)}）"
            lines.append(f"・{name}: {amount:,.0f}{UNITS[name]}{places}")
        for state, text in (
            (None, "それだけでは解決しないもの"),
            ("未確定", "時間内に分からないもの"),
        ):
            names = [k for k, v in self.needs.items() if v == state]
            if names:
                lines.append(f"{text}: {'、'.join(names)}")
        return "\n".join(lines)


def causes(data):
    """数えるだけで分かる原因を探す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    list of str
        原因の説明。
    """
    names = list(data.stages)
    usable = [i for i in names if data.stages[i].allowed]
    if not usable or not data.max_shelves:
        return ["棚を作れる工程がありません。"]
    found = []
    last = usable[0]
    after = {p: sum(data.days[p, i] for i in names[: names.index(last)]) for p in data.products}
    late = [p for p, item in data.products.items() if after[p] > item.promise]
    if late:
        found.append(f"{'、'.join(late)}は、{last}の棚から出しても、約束した納期に間に合いません。")
    # お客さんに一番近い棚に、持たなければならない体積の下限。
    if data.max_shelves == 1:
        found.append("棚が1か所だけなので、全製品の余分を1つの棚に入れることになります。")
    return found or [
        "一つの条件では説明できません。納期に間に合う場所の棚に、必要な余分が入りきりません。"
    ]


def diagnose(data, limit_s=15):
    """条件を一つずつ緩め、計画が立つ最小の量を求める。

    Parameters
    ----------
    data : Data
        計画が立たないと確かめた入力。
    limit_s : float
        対応一つあたりの制限時間（秒）。

    Returns
    -------
    Report
        原因と対応。
    """
    needs = {}
    for name in RELAX:
        found = solve(data, relax=name, limit_s=limit_s)
        if found.status == "最適":
            needs[name] = (found.value, found.extra)
        else:
            needs[name] = None if found.status == "実行不能" else "未確定"
    return Report(causes(data), needs)
