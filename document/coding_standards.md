# Python コード規約

- 求解の入口は各プロジェクトの `src/solver.py` に統一し、対応するテストは `test/test_solver.py` に置く。案件ごとに変わる条件は引数や入力ファイルから受け取り、呼び出し側から変更できるようにする。

- 各案件の `src/` に再利用する処理、`test/test_*.py` に pytest のテストを置く。ノートブックは実装を呼び出して結果を確認する。
- 関数・メソッドには NumPy 形式の日本語 docstring を書く。冒頭で役割を要約し、該当する節だけを `Parameters`、`Returns`（生成器は `Yields`）、`Raises`、`Notes` の順に置く。引数も戻り値もないテストは検証内容の要約でよい。
- 書籍の記号と実装の対応を説明し、時間・費用などの単位を変数名や docstring に明記する。入力データ、現行案、求解、結果の検算を分ける。
- 小例の全列挙や手計算と照合し、境界値、同点、実行不能、入力不備を検証する。変更後は既存環境で対象のテストと Ruff を実行する。

```python
def waiting_hours(ready_h: int, interval_h: int) -> int:
    """準備完了から次の出発までの待ち時間を求める。

    Parameters
    ----------
    ready_h : int
        計画開始から準備完了までの時間。
    interval_h : int
        運行間隔（時間）。0 は随時出発。

    Returns
    -------
    int
        待ち時間（時間）。
    """
    return (-ready_h) % interval_h if interval_h else 0
```
