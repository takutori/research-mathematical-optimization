# 久保幹雄『Pythonによる実務で役立つ最適化問題100+』

## 概要

久保幹雄著、朝倉書店刊の全3巻。Python と Jupyter を使い、具体的な最適化問題の定式化と解法を学ぶシリーズ。このリポジトリで最初に取り組む教材とする。

## 各巻

| 巻 | 副題・主な対象 | ISBN | 出版社の情報 |
| --- | --- | --- | --- |
| 1 | グラフ理論と組合せ最適化への招待。最適化の基本と、ネットワーク・グラフ上の問題を学ぶ。 | 978-4-254-12273-2 | [第1巻](https://www.asakura.co.jp/detail.php?book_code=12273) |
| 2 | 割当・施設配置・在庫最適化・巡回セールスマン。配置、在庫、巡回などの意思決定を扱う。 | 978-4-254-12274-9 | [第2巻](https://www.asakura.co.jp/detail.php?book_code=12274) |
| 3 | 配送計画・パッキング・スケジューリング。配送、詰め込み、作業順序などの応用問題を扱う。 | 978-4-254-12275-6 | [第3巻](https://www.asakura.co.jp/detail.php?book_code=12275) |

上記は出版社の紹介と目次をもとにした簡単な整理。詳細な内容と問題文は各巻を参照する。

## 参考サイト

- [opt100：Python言語による実務で使える100+の最適化問題](https://scmopt.github.io/opt100/)

最短路、最小木、フロー、割当、施設配置、在庫、巡回セールスマンなどの解説を参照できる。書籍と併せて学習に使う。

## 学習する範囲

opt100 の目次の順。書籍の章番号とは一致しないことがある。

| 題材 | 状況 | 補足 |
| --- | --- | --- |
| [最短路問題](https://scmopt.github.io/opt100/03sp.html) | 学習済み | 知識は [問題ケース早見表](../knowledge/problem_cases_vol1_graph.md)、案件は `work/2026-12-27_01`〜`03` |
| [最短路の列挙](https://scmopt.github.io/opt100/04k-shortest-paths.html) | 学習済み | 案件は作らず、[多目的最適化](../knowledge/problem_cases/multi_objective.md) を知識にまとめた。第k最短路は networkx の `shortest_simple_paths`、全パスの列挙は Graphillion（未導入。[Python 環境](../python-environment.md)）を使う |
| [最小木問題](https://scmopt.github.io/opt100/05mst.html) | 学習済み | 案件は作らず、[最小木](../knowledge/problem_cases/minimum_spanning_tree.md) と [定式化の選び方](../knowledge/formulation_selection.md) を知識にまとめた |
| [容量制約付き有向最小木問題](https://scmopt.github.io/opt100/06capmst.html) | 学習済み | 知識は [容量制約付き有向最小木](../knowledge/problem_cases/capacitated_arborescence.md)、案件は `work/2026-12-27_04` |
| [Steiner木問題](https://scmopt.github.io/opt100/08steiner.html) | 飛ばす | 一部の点だけをつなぐ最小木。必要になったら戻る |
| [最小費用流問題](https://scmopt.github.io/opt100/09mcf.html) | 学習済み | 知識は [最小費用流](../knowledge/problem_cases/min_cost_flow.md)、案件は `work/2026-12-27_05` |
| [最大流問題](https://scmopt.github.io/opt100/10maxflow.html) | 実装は飛ばす | 最小費用流との違いを [最小費用流](../knowledge/problem_cases/min_cost_flow.md) にまとめた |
| [多品種流問題](https://scmopt.github.io/opt100/11mcmcf.html) | 学習済み | 知識は [多品種流・ネットワーク設計](../knowledge/problem_cases/multi_commodity_flow.md)、案件は `work/2026-12-27_06`〜`09` |
| [グラフ分割問題](https://scmopt.github.io/opt100/17gpp.html) | 実装は飛ばす | 知識は [グラフ彩色と、最大クリーク・グラフ分割](../knowledge/problem_cases/graph_coloring.md) |
| [最大クリーク問題](https://scmopt.github.io/opt100/18clique.html) | 実装は飛ばす | 同上。彩色の下限として使った |
| [グラフ彩色問題](https://scmopt.github.io/opt100/19gcp.html) | 学習済み | 知識は同上、案件は `work/2026-12-27_10` |
| [マッチング問題](https://scmopt.github.io/opt100/30matching.html) | 飛ばす | 見分け方だけ [第2巻の早見表](../knowledge/problem_cases_vol2_assignment.md) にまとめた |
| [割当問題](https://scmopt.github.io/opt100/33ap.html) | 実装は飛ばす | 同上。一般化割当は、倉庫の案件（`work/2026-12-28_01`）の受け持ちの部分で使った |
| [2次割当問題](https://scmopt.github.io/opt100/34qap.html) | 学習済み | 知識は [2次割当](../knowledge/problem_cases/quadratic_assignment.md)、案件は `work/2026-12-28_00`。線形順序付けは説明だけ |
| [Weber問題](https://scmopt.github.io/opt100/39Weber.html) | 実装は飛ばす | 知識は [施設配置](../knowledge/problem_cases/facility_location.md) |
| [k-メディアン問題](https://scmopt.github.io/opt100/40kmedian.html) | 学習済み | 知識は [施設配置](../knowledge/problem_cases/facility_location.md) と [ハブの配置](../knowledge/problem_cases/hub_location.md)、案件は `work/2026-12-28_01`（容量制約付き）と `02`（r-割当のハブ）。非線形施設配置は説明だけ |
| [在庫最適化問題](https://scmopt.github.io/opt100/48newsboy.html) | 学習済み | 知識は [在庫](../knowledge/problem_cases/inventory.md)、案件は `work/2026-12-28_03`（適応型と途絶）、`04`（安全在庫配置）、`05`（複数品目の経済発注量）。新聞売り子と複数エシェロンは説明だけ |
| [動的ロットサイズ決定問題](https://scmopt.github.io/opt100/51lotsize.html) | 学習済み | 知識は [ロットサイズ](../knowledge/problem_cases/lot_sizing.md)、案件は `work/2026-12-28_06`（多段階・多品目）。1品目と単段階は説明だけ |
| [巡回セールスマン問題](https://scmopt.github.io/opt100/57tsp.html) | 学習済み | 知識は [巡回セールスマン](../knowledge/problem_cases/traveling_salesman.md)、案件は `work/2026-12-28_08`（塗装の色の順番）、`_09`（倉庫のピッキング）。階層的は説明だけ |
| [時間枠付き巡回セールスマン問題](https://scmopt.github.io/opt100/58twtsp.html) | 学習済み | 知識は [巡回セールスマン](../knowledge/problem_cases/traveling_salesman.md#5-時刻の約束がある時間枠付き)、案件は `work/2026-12-28_07`（保守点検の訪問。オリエンテーリングと合わせた形） |
| [配送計画問題](https://scmopt.github.io/opt100/61vrp.html) | 学習済み | 知識は [配送計画](../knowledge/problem_cases/vehicle_routing.md) と [第3巻の早見表](../knowledge/problem_cases_vol3_routing.md#配送計画問題)、案件は `work/2026-12-29_00`（店舗配送。時間枠付きと複数デポ）、`_01`（建材。分割配送）、`_02`（部品輸送。積み込み・積み降ろし型）、`_03`（貸切バス。運搬車スケジューリング） |
| [Euler閉路問題](https://scmopt.github.io/opt100/64euler.html) | 学習済み | 知識は [枝巡回](../knowledge/problem_cases/arc_routing.md) と [第3巻の早見表](../knowledge/problem_cases_vol3_routing.md#euler閉路問題)、案件は `work/2026-12-29_04`（道路点検。中国郵便配達人と田舎の郵便配達人）、`_05`（ごみ収集。容量制約付き枝巡回）、`_06`（直送便の帰り荷。空輸送最小化） |
| [パッキング問題](https://scmopt.github.io/opt100/68packing.html) | 学習済み | 知識は [パッキング](../knowledge/problem_cases/packing.md) と [第3巻の早見表](../knowledge/problem_cases_vol3_routing.md#パッキング問題)、案件は `work/2026-12-29_07`（鉄筋の切り出し。カッティングストック）、`_08`（トラックの積み合わせ。変動サイズベクトルパッキング）、`_09`（荷台への配置。2次元と、3次元の小さな例） |
| [集合被覆問題](https://scmopt.github.io/opt100/74scp.html) | 学習済み | 知識は [集合被覆](../knowledge/problem_cases/set_covering.md) と [第3巻の早見表](../knowledge/problem_cases_vol3_routing.md#集合被覆問題)。説明だけで、案件は作らない |
| [数分割問題](https://scmopt.github.io/opt100/76npp.html) | 学習済み | 知識は [数分割](../knowledge/problem_cases/number_partitioning.md) と [第3巻の早見表](../knowledge/problem_cases_vol3_routing.md#数分割問題)。説明だけで、案件は作らない |
| [ナップサック問題](https://scmopt.github.io/opt100/77mkp.html) | 学習済み | 知識は [ナップサック](../knowledge/problem_cases/knapsack.md) と [第3巻の早見表](../knowledge/problem_cases_vol3_routing.md#ナップサック問題)。説明だけで、案件は作らない |
| [スケジューリング問題](https://scmopt.github.io/opt100/78jssp.html) | 学習済み | 知識は [スケジューリング](../knowledge/problem_cases/scheduling.md) と [第3巻の早見表](../knowledge/problem_cases_vol3_routing.md#スケジューリング問題)。説明だけで、案件は作らない |
