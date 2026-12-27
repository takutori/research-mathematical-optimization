# 問題ケース早見表

問題名から定式化・解法・検算例を開ける。

| 問題ケース | 見分け方 | 主な解法 |
| --- | --- | --- |
| [通常の最短路](problem_cases/shortest_path.md) | 固定の枝費用の合計を最小化 | 非負ならダイクストラ法、負の枝があればベルマン–フォード法など |
| [資源制約付き最短路（加算型）](problem_cases/rcsp.md) | 累積量に上下限を課して費用を最小化 | 状態拡張・ラベル法、混合整数計画 |
| [時刻依存最短路](problem_cases/time_dependent.md) | 出発時刻で所要時間が変わり、最早到着を求める | FIFOなら時刻依存ダイクストラ法 |
| [時刻依存の資源制約付き最短路](problem_cases/time_dependent_rcsp.md) | 便待ちなどを含めた期限と資源枠の下で費用を最小化 | 工程が非巡回なら状態を拡張した動的計画法 |
| [所要時間がばらつく資源制約付き最短路](problem_cases/stochastic_rcsp.md) | 期限を守る確率に条件が付く | 独立なら到着時刻の分布を持つラベル法 |
| [資源の種類が多い資源制約付き最短路](problem_cases/multi_resource_rcsp.md) | 年度ごとの予算など、守る上限が何十種類もある | 混合整数線形計画 |
| [多目的最適化](problem_cases/multi_objective.md) | 費用と時間など、両立しない目的が二つ以上ある | 重み付き和やε制約法で目的を一つに直す。候補を並べるならラベル法 |
| [最小木](problem_cases/minimum_spanning_tree.md) | 全部の点を最小の費用でつなぐ | Kruskal法。容量などの条件が付けば混合整数線形計画 |

数式の書き方で迷ったら [定式化の選び方](formulation_selection.md) を見る。
