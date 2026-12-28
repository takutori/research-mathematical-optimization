"""要望を守る生産の計画がないときの、原因と最小の対応量を調べる。"""

from collections import defaultdict
from dataclasses import dataclass

from .solver import RELAX, solve

UNITS = dict(zip(RELAX, ("分", "個", "個"), strict=True))


@dataclass(frozen=True)
class Report:
    """診断の結果。causes は原因の説明の一覧。needs は対応から (最小の合計, 内訳) への対応で、
    その対応だけでは解決しないとき None、時間内に確定しないとき「未確定」。内訳は、工程か品目の
    名前から量への対応。"""

    causes: list
    needs: dict

    def message(self):
        """担当者に返す文を作る。"""
        lines = ["要望をすべて守る生産の計画はありません。"]
        lines += [f"原因: {text}" for text in self.causes]
        works = {k: v for k, v in self.needs.items() if v and v != "未確定"}
        if works:
            lines.append("次のどれか一つの対応で、計画が立ちます。")
        for name, (amount, detail) in works.items():
            split = "、".join(f"{k} {v:,.0f}" for k, v in detail.items())
            lines.append(f"・{name}: 合計{amount:,.0f}{UNITS[name]}（{split}）")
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
    found, net = [], data.net()
    late = [p for p, need in net.items() if need[-1] > 0]
    if late:
        found.append(
            f"{'、'.join(late)}の始めの在庫が足りません。"
            "今日から作っても、親の品目を作る日や、出荷の日に間に合いません。"
        )
    for stage, room in data.capacity.items():
        here = {p: sum(net[p].values()) for p, v in data.items.items() if v.stage == stage}
        least = sum(
            data.items[p].minutes * n + data.items[p].setup_minutes for p, n in here.items() if n
        )
        if least > sum(room):
            found.append(
                f"{stage}は、段取りを品目ごとに1回だけにしても{least:,.0f}分かかりますが、"
                f"作業時間は合計{sum(room):,.0f}分です。"
            )
    return found or [
        (
            "合計の時間は足りていますが、日ごとの時間と、段取りの回数と、出荷の日が両立しません。"
            "まとめて作ると出荷に間に合わず、こまめに作ると段取りで時間がなくなります。"
        )
    ]


def diagnose(data, limit_s=10):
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
            split = defaultdict(float)
            for (key, _), amount in found.detail.items():
                split[key] += amount
            needs[name] = (found.extra, dict(split))
        else:
            needs[name] = None if found.status == "実行不能" else "未確定"
    return Report(causes(data), needs)
