"""定尺の在庫で注文を切りきれないときの、原因と必要な対応を調べる。"""

import math
from dataclasses import dataclass

from .solver import check, read_data, solve


@dataclass(frozen=True)
class Report:
    """診断の結果。

    status は 足りる・足りない・未確定。buy は買い足す本数の (下限, 確実に足りる本数)、
    defer は先に送る本数の (下限, 見つかった値)、left は先に送る注文の名前と本数。
    longest は、定尺より長い注文があるときに要る定尺の長さ（mm）。
    """

    status: str
    causes: tuple
    buy: tuple | None = None
    defer: tuple | None = None
    left: tuple = ()
    longest: int | None = None

    def message(self):
        """利用者に見せる文にする。"""
        if self.status == "足りる":
            return "在庫で切りきれます。"
        head = {
            "足りない": "在庫の定尺では、注文を切りきれません。",
            "未確定": "在庫で足りる切り方は見つかっていません。足りないとも言い切れません。",
        }
        lines = [head[self.status], "原因：", *(f"- {c}" for c in self.causes)]
        if self.longest:
            lines.append(f"対応：{self.longest}mm以上の定尺を使う。")
            return "\n".join(lines)

        def span(pair):
            low, high = pair
            return f"{high}本" if low == high else f"{low}〜{high}本"

        names = "、".join(f"{name}{n}本" for name, n in self.left)
        lines += [
            "次のどちらか一つで対応できます。",
            f"- 定尺を買い足す：{span(self.buy)}",
            f"- 注文の一部を先に送る：{span(self.defer)}（例：{names}）",
        ]
        return "\n".join(lines)


def causes_of(data, bound):
    """長さの合計、本数の上限、組合せの順に、足りない原因を探す。

    Parameters
    ----------
    data : Data
        入力。
    bound : int
        要る定尺の本数の下界。

    Returns
    -------
    tuple of str
        原因の文。
    """
    total = sum(o.count * (o.length + data.kerf) for o in data.orders)
    by_length = math.ceil(total / (data.stock + data.kerf))
    pieces = sum(o.count for o in data.orders)
    by_count = math.ceil(pieces / data.max_pieces)
    found = []
    if by_length > data.available:
        found.append(f"端材がまったく出ないとしても{by_length}本要る（在庫は{data.available}本）")
    if by_count > data.available:
        found.append(f"1本から{data.max_pieces}本までなので、{pieces}本取るのに{by_count}本要る")
    if not found and bound > data.available:
        found.append(f"長さの合計は足りるが、端材が必ず出るので、少なくとも{bound}本要る")
    return tuple(found or [f"見つかった切り方では足りないが、下界は{bound}本で在庫以下"])


def diagnose(data):
    """在庫で足りるかを判定し、足りなければ対応ごとの最小の量を求める。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    Report
        判定、原因、対応の量。
    """
    long = [o for o in data.orders if o.length > data.stock]
    if long:
        causes = tuple(f"{o.name}（{o.length}mm）は、定尺{data.stock}mmから取れない" for o in long)
        return Report("足りない", causes, longest=max(o.length for o in long))
    check(data)
    found = solve(data)
    if found.bars <= data.available:
        return Report("足りる", ())
    later = solve(data, defer=True)
    if later.value == 0:
        return Report("足りる", ())
    made = [sum(p[i] * times for p, times in later.plan) for i in range(len(data.orders))]
    left = tuple(
        (o.name, o.count - n) for o, n in zip(data.orders, made, strict=True) if o.count > n
    )
    return Report(
        "足りない" if found.bound > data.available else "未確定",
        causes_of(data, found.bound),
        (max(found.bound - data.available, 0), found.bars - data.available),
        (later.bound, later.value),
        left,
    )


if __name__ == "__main__":
    print(diagnose(read_data()).message())
