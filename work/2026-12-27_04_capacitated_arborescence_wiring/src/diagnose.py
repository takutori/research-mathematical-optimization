"""配線できないときに、原因と、条件ごとの最小の緩和量を求める。"""

import math
import time
from dataclasses import dataclass, field, replace

from .solver import audit, solve

# 名前: (条件の項目, 刻み, 案内の文)
RELAX = {
    "電圧降下": ("max_drop_v", 0.1, "電圧降下の上限を{:.1f}Vにする"),
    "出力口": ("cabinet_ports", 1, "制御盤の出力口を{}口にする"),
    "電流": ("max_current_a", 0.1, "1系統の電流の上限を{:.1f}Aにする"),
}
# 電源の24Vから、機器の最低動作電圧20Vまで下がる分。これより緩めると機器が止まる。
LARGEST_DROP_V = 4.0


@dataclass(frozen=True)
class Need:
    """一つの条件だけを緩めるときの値。

    status は次のどれか。
    「最小」: value なら配線でき、1刻み小さいと配線できないと証明した。
    「十分」: value なら配線できる。もっと小さい値でよいかは未確認。
    「不可」: この条件を、意味のある最大の値まで緩めても配線できない。
    「未確定」: 制限時間内に、配線できる値が見つからなかった。
    """

    status: str
    value: float | None = None


@dataclass(frozen=True)
class Diagnosis:
    """配線できない原因と対応。

    need は、条件の名前から Need への対応。deferred は、条件を緩めないときに
    接続を見送る機器の ID。proven は、見送る台数が最小と証明できたか。
    """

    cause: str
    devices: tuple[str, ...]
    need: dict = field(default_factory=dict)
    deferred: tuple[str, ...] | None = None
    proven: bool = False

    def message(self):
        """利用者に返す文を作る。

        Returns
        -------
        str
            原因と、選べる対応。
        """
        head = f"全部の機器は配線できません。原因: {self.cause}"
        if self.devices:
            head += f"（{', '.join(self.devices)}）"
        note = "（もっと小さい緩和で済む可能性があります）"
        lines = [head, "次のどれか一つで配線できます。"]
        for name, need in self.need.items():
            if need.value is not None:
                text = RELAX[name][2].format(need.value)
                lines.append(f"・{text}{'' if need.status == '最小' else note}")
        if self.deferred:
            lines.append(
                f"・{', '.join(self.deferred)}を別の電源につなぐ"
                f"{'' if self.proven else '（台数はもっと減らせる可能性があります）'}"
            )
        for name, need in self.need.items():
            if need.status == "不可":
                limit = f"を{LARGEST_DROP_V}Vまで" if name == "電圧降下" else "だけを"
                lines.append(f"{name}{limit}緩めても配線できません。")
            elif need.status == "未確定":
                lines.append(f"{name}を緩めて配線できるかは、時間内に分かりませんでした。")
        return "\n".join(lines)


def cause_of(devices, settings):
    """配線できない原因を、簡単な必要条件から順に分類する。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        条件。

    Returns
    -------
    tuple of (str, tuple of str)
        原因と、関係する機器。「機器の組合せ」は、個別にも電流の合計でも
        足りているのに、全部を同時には配線できないことを表す。

    Notes
    -----
    1台だけの問題では中継を使えない。長さは最短なので、直接つないで上限を
    超える機器は、ほかの機器を経由しても上限を超える。
    """
    alone = tuple(
        d.id for d in devices if solve([d], settings, first=True).status == "実行不能"
    )
    if alone:
        return "単独でも上限を超える機器がある", alone
    total = sum(d.current_a for d in devices)
    if total > settings.cabinet_ports * settings.max_current_a + 1e-9:
        return "電流の合計が供給能力を超える", ()
    return "機器の組合せ", ()


def least(devices, settings, name, deadline, probe_s=2):
    """一つの条件だけを緩め、配線できる最小の値を二分探索で求める。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        配線できないと分かっている条件。
    name : str
        RELAX の名前。
    deadline : float
        time.perf_counter() で表した終了時刻。
    probe_s : float
        1回の判定の制限時間（秒）。

    Returns
    -------
    Need
        探索の結果。

    Notes
    -----
    条件を緩めると、守れていた配線は守れるままなので、配線できるかどうかは
    値に対して単調である。判定が間に合わなかった値は、配線できないものとして
    探索を進め、結果を「十分」とする。配線が見つかれば、その配線が実際に使う
    値まで、範囲の上端を下げる。
    """
    key, step, _ = RELAX[name]
    scale = round(1 / step)
    base = getattr(settings, key)
    total = sum(d.current_a for d in devices)
    top = {"出力口": len(devices), "電圧降下": LARGEST_DROP_V, "電流": total}[name]

    last = math.ceil((top - base) * scale - 1e-6)
    if last <= 0:
        return Need("不可")

    def value(k):
        return base + k if step == 1 else round(base + k / scale, 1)

    def test(k):
        left = deadline - time.perf_counter()
        if left <= 0:
            return None
        found = solve(
            devices,
            replace(settings, **{key: value(k)}),
            time_limit_s=min(probe_s, left),
            first=True,
        )
        if not found.parent:
            return False if found.status == "実行不能" else None
        checked = audit(devices, settings, found.parent)
        used = {
            "出力口": list(found.parent.values()).count(0),
            "電圧降下": max(checked["drop_v"].values()),
            "電流": max(checked["current_a"].values()),
        }[name]
        # 刻みの端数で、守れる値を下回らないようにする。
        return min(k, max(1, math.ceil((used - base) * scale - 1e-6)))

    high = test(last)
    if not high:
        return Need("不可" if high is False else "未確定")
    low, refuted = 0, 0
    while high - low > 1:
        middle = (low + high) // 2
        answer = test(middle)
        if answer:
            high = answer
        else:
            low = middle
            if answer is False:
                refuted = middle
    return Need("最小" if refuted == high - 1 else "十分", value(high))


def diagnose(devices, settings, budget_s=12, probe_s=2):
    """原因を分類し、条件を一つずつ緩めて必要な値を求める。

    Parameters
    ----------
    devices : list of Device
        機器。
    settings : Settings
        配線できないと分かっている条件。
    budget_s : float
        診断全体の制限時間（秒）。原因の分類は含まない。
    probe_s : float
        1回の判定の制限時間（秒）。

    Returns
    -------
    Diagnosis
        原因と対応。
    """
    cause, alone = cause_of(devices, settings)
    deadline = time.perf_counter() + budget_s
    left = solve(devices, settings, "見送り", time_limit_s=min(probe_s, budget_s))
    deferred = (
        tuple(d.id for j, d in enumerate(devices, 1) if j not in left.parent)
        if left.cost_kyen is not None
        else None
    )
    need = {}
    for number, name in enumerate(RELAX):
        now = time.perf_counter()
        share = (deadline - now) / (len(RELAX) - number)
        need[name] = least(devices, settings, name, now + share, probe_s)
    # 配線できないと分かっているので、見送りが1台ならそれが最小である。
    proven = left.status == "最適" or (deferred is not None and len(deferred) == 1)
    return Diagnosis(cause, alone, need, deferred, proven)
