"""架空の手配見積を固定の料金・所要時間表から生成する。"""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 工程、作業名、基本料金（千円）、所要時間、社内確認分数
STEPS = [
    ("M", "切削・バリ取り", 32, 17, 40),
    ("I", "寸法検査", 6, 5, 65),
    ("W", "洗浄・マスキング", 4, 4, 20),
    ("P", "無電解ニッケルめっき", 14, 13, 20),
    ("Q", "最終検査・承認", 7, 6, 85),
    ("H", "防錆梱包・書類発行", 3, 3, 15),
]


def quotes():
    """演習用の作業・輸送見積を順に生成する。

    Yields
    ------
    tuple
        開始・終了状態、作業名、円、時間、担当分数、運行間隔。
    """
    previous = ["S"]
    for k, (code, task, price, hours, minutes) in enumerate(STEPS):
        ready = []
        for site in range(4):
            name = f"{code}{site+1}"
            arrival = name + "_in"
            ready.append(name)
            for i, origin in enumerate(previous):
                distance = abs(site - i)
                if origin != "S" and distance == 3:
                    continue
                for mode, fee, duration, interval in [
                    ("定期便", 1 + distance, 2 + distance, 8),
                    ("専用便", 5 + 2 * distance, 1 + distance, 0),
                ]:
                    yield origin, arrival, mode, fee * 1000, duration, 5, interval
            # 拠点別の単価・処理速度・社内確認負担の差を工程ごとに入れ替える。
            rank = (site + k) % 4
            fee = price + [0, 2, 3, 1][rank]
            duration = hours + [2, 0, -1, 1][rank]
            qa = minutes - [0, 5, 0, 10][rank]
            yield arrival, name, task + "（通常）", fee * 1000, duration, qa, 0
            yield arrival, name, task + "（優先・記録代行）", (fee + 5) * 1000, max(1, duration // 2), max(5, qa // 2), 0
        previous = ready
    for origin in previous:
        yield origin, "T", "定期集荷", 2000, 1, 5, 8
        yield origin, "T", "臨時集荷", 6000, 1, 5, 0


if __name__ == "__main__":
    with (ROOT / "quotes.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["id", "from_state", "to_state", "operation", "cost_yen", "elapsed_h", "qa_min", "interval_h"])
        for i, row in enumerate(quotes(), 1):
            writer.writerow([f"R{i:03}", *row])
