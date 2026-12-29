"""荷物が荷台に載りきらないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass, replace

from .solver import DEPTH, Result, area_bound, read_data, shapes, solve


@dataclass(frozen=True)
class Report:
    """診断の結果。

    status は 載る・載らない・未確定。longer は足りない奥行きの (下限, 見つかった値)（cm）。
    幅に収まらない荷物があれば None。later は荷物を残すときの置き方、left は残す荷物の名前。
    turning は、全部の荷物を回してよいとしたときに載るか（載る・載らない・未確定）。
    """

    status: str
    causes: tuple
    longer: tuple | None = None
    later: Result | None = None
    left: tuple = ()
    turning: str = ""

    def message(self):
        """利用者に見せる文にする。"""
        if self.status == "載る":
            return "全部の荷物が載ります。"
        lines = [
            "荷物が、荷台に載りきりません。"
            if self.status == "載らない"
            else "載る置き方は見つかっていません。載らないとも言い切れません。",
            "原因：",
            *(f"- {c}" for c in self.causes),
            "対応：",
        ]
        if self.longer:
            low, high = self.longer
            text = f"{high}cm" if low == high else f"{low}〜{high}cm"
            lines.append(f"- 奥行きがあと{text}長い荷台を使う")
        turn = {"載る": "載る", "載らない": "それでも載らない"}.get(
            self.turning, "時間内に決まらない"
        )
        lines.append(f"- 回せない荷物も回してよいことにする：{turn}")
        note = "" if self.later.status == "最適" else "（もっと少なくできるかもしれない）"
        lines.append(f"- 次の便に回す：{len(self.left)}個{note}（例：{'、'.join(self.left)}）")
        return "\n".join(lines)


def judge(data, limit_s=10):
    """荷台の奥行きに収まるかを、最適値と下界から判定する。

    Returns
    -------
    tuple
        (載る・載らない・未確定, 求解の結果)。
    """
    found = solve(data, limit_s=limit_s)
    if found.status == "実行不能":
        return "載らない", found
    if found.length <= data.bed[DEPTH]:
        return "載る", found
    return ("載らない" if found.bound > data.bed[DEPTH] else "未確定"), found


def causes_of(data, found):
    """荷物1つずつ、面積の合計、置き方の順に原因を探す。

    Parameters
    ----------
    data : Data
        入力。
    found : Result
        奥行きを最小にした結果。

    Returns
    -------
    tuple of str
        原因の文。
    """
    causes, depth = [], data.bed[DEPTH]
    for i, box in enumerate(data.boxes):
        options = shapes(data, i)
        if not options:
            causes.append(f"{box.name}は、1つだけでも荷台の幅に収まらない")
        elif min(size[DEPTH] for _, size in options) > depth:
            causes.append(f"{box.name}は、1つだけでも荷台の奥行きに収まらない")
    if causes:
        return tuple(causes)
    need = area_bound(data)
    if need > depth:
        return (f"面積の合計だけで、奥行きが{need}cm要る（荷台は{depth}cm）",)
    text = f"面積の合計なら奥行き{need}cmで足りるが、重ならないように置くと"
    if found.status == "最適":
        return (f"{text}{found.length}cm要る",)
    return (f"{text}、見つけた中で一番短い置き方が{found.length}cmになる",)


def diagnose(data, limit_s=10):
    """載りきるかを判定し、載りきらなければ対応ごとの量を求める。

    Parameters
    ----------
    data : Data
        入力。
    limit_s : float
        求解1回あたりの制限時間（秒）。

    Returns
    -------
    Report
        判定、原因、対応の量。
    """
    status, found = judge(data, limit_s)
    if status == "載る":
        return Report(status, ())
    free = replace(data, boxes=tuple(replace(b, turn=True) for b in data.boxes))
    later = solve(data, leave=True, limit_s=limit_s)
    longer = None
    if found.places:
        depth = data.bed[DEPTH]
        longer = (max(-int(-found.bound // 1) - depth, 0), found.length - depth)
    return Report(
        status,
        causes_of(data, found),
        longer,
        later,
        tuple(data.boxes[i].name for i in later.left),
        judge(free, limit_s)[0],
    )


if __name__ == "__main__":
    print(diagnose(read_data()).message())
