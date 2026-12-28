"""行けない棚があるときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass, replace
from itertools import combinations

from .solver import Result, read_data, solve, unreachable


@dataclass(frozen=True)
class Report:
    """診断の結果。

    items は集められない品、opened は空ければすべて集められる、最も少ない通れない所、
    after は空けた後の結果、later は集められない品を後回しにした結果。
    """

    items: tuple
    opened: tuple
    after: Result
    later: Result | None

    def message(self):
        """利用者に見せる文にする。"""
        places = "、".join(f"通路{a}の{place(b)}" for a, b in self.opened)
        lines = [
            f"{'、'.join(self.items)}の棚まで行けません。",
            "次のどちらかで集められます。",
            f"- 通れない所を{len(self.opened)}か所空ける（{places}）：歩く距離は{self.after.value:.0f}m",
        ]
        if self.later:
            lines.append(
                f"- {len(self.items)}品を後回しにする：残りの歩く距離は{self.later.value:.0f}m"
            )
        return "\n".join(lines)


def place(b):
    """通れない所の番号を、読める言葉にする。"""
    return f"棚{b}の奥" if b else "入口"


def diagnose(data, limit_s=10):
    """空ける場所の数を1か所ずつ増やし、すべての品に行ける最も少ない組を探す。

    同じ数の組が複数あれば、歩く距離が最も短くなる組を選ぶ。

    Parameters
    ----------
    data : Data
        実行不能と分かった入力。
    limit_s : float
        1回の求解の制限時間（秒）。

    Returns
    -------
    Report
        集められない品と、二つの対応の結果。
    """
    lost = {item for i in unreachable(data) for item in data.stops[i].items}
    for size in range(1, len(data.blocked) + 1):
        trials = []
        for opened in combinations(data.blocked, size):
            left = tuple(b for b in data.blocked if b not in opened)
            trial = replace(data, blocked=left)
            if not unreachable(trial):
                trials.append((solve(trial, limit_s), opened))
        if trials:
            after, opened = min(trials, key=lambda t: (t[0].value, t[1]))
            break
    rest = tuple(p for p in data.picks if p.item not in lost)
    later = solve(replace(data, picks=rest), limit_s) if rest else None
    return Report(tuple(p.item for p in data.picks if p.item in lost), opened, after, later)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
