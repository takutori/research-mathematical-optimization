"""現行案と各条件の提案を比較し、手配明細を保存する。"""

import csv

if __package__:
    from .solver import CURRENT, ROOT, read_quotes, schedule, solve
else:
    from solver import CURRENT, ROOT, read_quotes, schedule, solve


def clock(hours):
    """月曜09時を起点とする経過時間を曜日と時刻に変換する。

    Parameters
    ----------
    hours : int
        経過時間。

    Returns
    -------
    str
        曜日と24時間表記の時刻。
    """
    day, hour = divmod(9 + hours, 24)
    return f"{'月火水木金土日'[day % 7]}曜{hour:02}:00"


def run():
    """現行案、基本条件、二つの変更条件を原票から再計算する。

    Returns
    -------
    list of dict
        出力した手配明細。費用は円、作業負荷は分で記録する。
    """
    quotes = read_quotes()
    baseline = sum(row["cost_yen"] for row in schedule(quotes, CURRENT))
    results = []
    for name, edges, limit in [
        ("現行", quotes, 240),
        ("基本", quotes, 240),
        ("P1休止", [q for q in quotes if q.to_state != "P1_in"], 240),
        ("品質180分", quotes, 180),
    ]:
        if name == "現行":
            ids = CURRENT
            expected = baseline
            count = "比較元"
        else:
            plan, earliest = solve(edges, qa_limit=limit)
            if plan is None:
                reason = (
                    "品質枠内の経路なし"
                    if earliest is None
                    else f"最早 {clock(earliest)}"
                )
                print(name, reason)
                continue
            ids, expected, count = plan.ids, plan.cost_yen, f"最安{plan.count}件"
        rows = schedule(edges, ids)
        cost = sum(row["cost_yen"] for row in rows)
        slack = 64 - rows[-1]["end_h"]
        capacity = limit - rows[-1]["cumulative_qa_min"]
        if cost != expected or (name != "現行" and min(slack, capacity) < 0):
            raise ValueError(f"{name}の検算が一致しません")
        print(
            name,
            count,
            f"{cost:,}円、削減{baseline - cost:,}円、余裕{slack}時間・{capacity}分",
        )
        for row in rows:
            results.append(
                {
                    "case": name,
                    **row,
                    "start": clock(row["start_h"]),
                    "end": clock(row["end_h"]),
                }
            )
    with (ROOT / "output/schedules.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as out:
        writer = csv.DictWriter(out, fieldnames=results[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    return results


if __name__ == "__main__":
    run()
