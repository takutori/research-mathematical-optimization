"""演習用の入力データを作る。会社、色、洗浄の時間はすべて架空。"""

import csv
import json

from .solver import ROOT, Color

SPECIAL = 60
LAST = Color("紺", "青", 18, False, 0)
COLORS = (
    Color("白", "無彩", 96, False, 35),
    Color("アイボリー", "黄", 90, False, 20),
    Color("クリーム", "黄", 84, False, 15),
    Color("薄グレー", "無彩", 76, False, 25),
    Color("黄", "黄", 72, False, 15),
    Color("水色", "青", 74, False, 15),
    Color("若草", "緑", 66, False, 10),
    Color("オレンジ", "赤", 58, False, 10),
    Color("赤", "赤", 40, False, 20),
    Color("青", "青", 38, False, 20),
    Color("緑", "緑", 36, False, 15),
    Color("濃グレー", "無彩", 34, False, 20),
    Color("茶", "赤", 24, False, 10),
    Color("黒", "無彩", 5, False, 35),
    Color("シルバー", "無彩", 74, True, 30),
    Color("ガンメタ", "無彩", 30, True, 20),
    Color("青メタ", "青", 35, True, 15),
    Color("赤メタ", "赤", 36, True, 15),
)


def wash_minutes(a, b, lighten=1.0, metal=1.0, limit=70):
    """色 a の次に色 b を塗るときの洗浄の時間（分）を作る。

    暗い色へは短く、明るい色へは長い。色味が変わると長く、メタリックの後はさらに長い。

    Parameters
    ----------
    a, b : Color
        前の色と次の色。
    lighten, metal : float
        明るい色へ戻るときと、メタリックの後の洗浄を、何倍にするか。
    limit : int
        メタリックの直後に塗れない、ソリッドの明るさの下限。

    Returns
    -------
    int or None
        分。その順で塗れなければ None。
    """
    if a.metallic and not b.metallic and b.lightness >= limit:
        return None
    if a.hue == "赤" and not a.metallic and b.lightness >= 90:
        return None
    gap = b.lightness - a.lightness
    minutes = 5 + (0.30 * lighten * gap if gap > 0 else -0.04 * gap)
    if a.hue != b.hue:
        minutes += 7 if gap > 0 else 3
    if a.metallic and not b.metallic:
        minutes += 12 * metal
    elif b.metallic and not a.metallic:
        minutes += 4
    return round(minutes)


def closing_minutes(a):
    """終業時に、ラインを洗う時間（分）。濃い色とメタリックは長い。"""
    return round(10 + 0.1 * (100 - a.lightness) + (6 if a.metallic else 0))


def wash_table(last, colors, **options):
    """前日の最後の色と今日の色から、洗浄時間の表を作る。形は solver.Data.wash と同じ。"""
    rows = (last, *colors)
    return tuple(
        (
            closing_minutes(a),
            *(0 if a is b else wash_minutes(a, b, **options) for b in colors),
        )
        for a in rows
    )


def main():
    """入力の3ファイルを、案件のフォルダに書く。"""
    with (ROOT / "colors.csv").open("w", encoding="utf-8", newline="") as f:
        rows = [(v.name, v.hue, v.lightness, int(v.metallic), v.minutes) for v in (*COLORS, LAST)]
        names = ("name", "hue", "lightness", "metallic", "minutes")
        csv.writer(f, lineterminator="\n").writerows((names, *rows))
    names = [v.name for v in COLORS]
    table = wash_table(LAST, COLORS)
    with (ROOT / "wash.csv").open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(("from", "終業時", *names))
        for name, row in zip((LAST.name, *names), table, strict=True):
            out.writerow((name, *("" if v is None else v for v in row)))
    text = json.dumps({"last_color": LAST.name, "special_minutes": SPECIAL}, ensure_ascii=False)
    (ROOT / "settings.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
