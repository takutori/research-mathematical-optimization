"""要望を守る発注の計画がないときの、原因と最小の対応量を調べる。"""

from dataclasses import dataclass

from .solver import RELAX, solve

UNITS = dict(zip(RELAX, ("m²", "品目", "品目"), strict=True))


@dataclass(frozen=True)
class Report:
    """診断の結果。causes は原因の説明の一覧。needs は対応から (最小の量, 外に出す品目) への対応で、
    その対応だけでは解決しないとき None、時間内に確定しないとき「未確定」。"""

    causes: list
    needs: dict

    def message(self):
        """担当者に返す文を作る。"""
        lines = ["要望をすべて守る発注の計画はありません。"]
        lines += [f"原因: {text}" for text in self.causes]
        works = {k: v for k, v in self.needs.items() if v and v != "未確定"}
        if works:
            lines.append("次のどれか一つの対応で、計画が立ちます。")
        for name, (amount, outside) in works.items():
            detail = f"（{'、'.join(outside)}）" if outside else ""
            size = f"{amount:,.1f}" if name == RELAX[0] else f"{amount:.0f}"
            lines.append(f"・{name}: {size}{UNITS[name]}{detail}")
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
    found = []
    # どの品目も、使う週の初めには、少なくともその週の分がある。
    need = sum(v.size * v.demand for v in data.items.values())
    if need > data.floor:
        found.append(f"1週間に使う分だけで{need:.1f} m²要りますが、倉庫は{data.floor:g} m²です。")
    least = len(data.items) / max(data.cycles)
    if least > data.receipts:
        found.append(
            f"全品目を{max(data.cycles)}週おきにしても、週に平均{least:.1f}品目が届きます。"
            f"受け取れるのは{data.receipts}品目までです。"
        )
    return found or [
        (
            "倉庫の広さと、受け取れる品目の数が、両立しません。"
            "まとめて頼むと倉庫に入らず、こまめに頼むと受け取りきれません。"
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
            needs[name] = (found.extra, found.outside)
        else:
            needs[name] = None if found.status == "実行不能" else "未確定"
    return Report(causes(data), needs)
