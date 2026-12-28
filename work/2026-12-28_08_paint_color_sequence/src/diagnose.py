"""1本の順に並べられないときの、原因と必要な対応を調べる。"""

from dataclasses import dataclass

import networkx as nx

from .solver import RELAX, arcs_of, audit, read_data, solve


@dataclass(frozen=True)
class Report:
    """診断の結果。causes は原因の文、needs は対応から求解の結果、details は説明の文。"""

    causes: tuple
    needs: dict
    details: dict

    def message(self):
        """利用者に見せる文にする。"""
        lines = ["今日の色を、1本の順に並べられません。", "原因："]
        lines += [f"- {c}" for c in self.causes]
        lines.append("次のどれか一つで並べられます。")
        for name, found in self.needs.items():
            text = {"実行不能": "この対応だけでは並べられない", "未確定": "時間内に決まらない"}
            lines.append(f"- {name}：{text.get(found.status) or self.details[name]}")
        return "\n".join(lines)


def causes_of(data):
    """塗れる組だけを枝にしたグラフを見て、簡単な原因から順に探す。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    tuple of str
        原因の文。
    """
    size, arcs = len(data.colors) + 1, arcs_of(data)
    graph = nx.DiGraph(list(arcs))
    graph.add_nodes_from(range(size))
    found = []
    for i in range(1, size):
        if not graph.in_degree(i):
            found.append(f"{data.name(i)}の直前に塗れる色がない")
        if not graph.out_degree(i):
            found.append(f"{data.name(i)}の直後に塗れる色がない")
    if found:
        return tuple(found)
    reached = nx.descendants(graph, 0) | {0}
    if len(reached) < size:
        names = "、".join(data.name(i) for i in range(size) if i not in reached)
        return (f"前日の最後の色から始めると、{names}にたどり着けない",)
    pairs = nx.Graph([(("出", i), ("入", j)) for i, j in arcs])
    matched = nx.bipartite.maximum_matching(pairs, [v for v in pairs if v[0] == "出"])
    if len(matched) < 2 * size:
        return ("前に塗れる色が少ない色どうしで、同じ色を取り合っている",)
    return ("どの色にも前後の相手はあるが、輪が分かれてしまい、1本につながらない",)


def diagnose(data, limit_s=10):
    """対応ごとに、必要な最小の量を求める。

    Parameters
    ----------
    data : Data
        実行不能と分かった入力。
    limit_s : float
        対応一つあたりの制限時間（秒）。

    Returns
    -------
    Report
        原因と、対応ごとの結果。
    """
    needs, details = {}, {}
    for name in RELAX:
        found = needs[name] = solve(data, relax=name, limit_s=limit_s)
        if found.status != "最適":
            continue
        if name == "色を翌日に回す":
            left = [v.name for k, v in enumerate(data.colors, 1) if k not in found.order]
            details[name] = f"{found.amount}色（例：{'、'.join(left)}）"
        else:
            steps = audit(data, found.order, special=True)[1]
            pairs = [
                f"{data.name(i)}→{data.name(j)}" for i, j, _ in steps if data.wash[i][j] is None
            ]
            details[name] = f"{found.amount}回（{'、'.join(pairs)}）"
    return Report(causes_of(data), needs, details)


if __name__ == "__main__":
    print(diagnose(read_data()).message())
