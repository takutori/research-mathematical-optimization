# Python 環境

## 現在の推奨：Python 3.14

Windows / Python 3.15 では OSQP 1.1.3 のソースビルドが発生し、コンパイラ不足で停止したため、互換性を優先して Python 3.14 系の最新安定版に変更する。以下を使用する。下に残した 3.15 の手順は過去の経緯であり、現在は使用しない。

```powershell
uv python install 3.14
uv venv --python 3.14 --clear
uv add --upgrade gurobipy highspy mypulp pulp networkx matplotlib plotly numpy pandas requests seaborn "streamlit>=1.69.0" scikit-learn statsmodels pydot cspy ortools cvxpy yfinance numba grblogtools pyscipopt heapdict scipy lkh
uv add --upgrade --group dev jupyterlab ipykernel ipywidgets nbformat pytest ruff
```

Graphillion・IntvalPy・Riskfolio-Lib は現時点では後回し。全体のインストール成功は未検証。ライブラリは最新の互換版を優先する。

Python とライブラリは安定版の最新版を優先する。現在の Python 指定は 3.15。ライブラリのインストールはユーザーが行う。全依存の解決・実行互換性はまだ未確認。

## 初回セットアップ（PowerShell）

リポジトリのルートで実行する。既存の `.venv` は Python 3.13 で作成したため、3.15 に切り替える際は Jupyter 等を終了し、以下で作り直す。必要な Python の取得もユーザーが行う。

```powershell
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.cache/uv'
uv self update
uv python install 3.15.3
uv venv --python 3.15.3 --clear
.\.venv\Scripts\python.exe -c "import sys, builtins; print(sys.version); print('sentinel:', hasattr(builtins, 'sentinel'))"
uv add --upgrade gurobipy highspy mypulp pulp networkx matplotlib plotly numpy pandas requests seaborn "streamlit>=1.69.0" scikit-learn statsmodels pydot graphillion cspy ortools cvxpy riskfolio-lib yfinance numba grblogtools pyscipopt heapdict scipy intvalpy lkh
```

主に Gurobi の Python API `gurobipy` を使う。無料のオープンソースソルバーとして HiGHS の Python API `highspy` も導入する。両者の API は異なるため、コードはそのまま置き換えられない。

上のコマンドは opt100 の「動作環境」に掲載されたライブラリ一式に、無料ソルバー HiGHS と PuLP の直接指定を加えたもの。掲載された古いバージョン制約は引き継がず、`--upgrade` で依存条件を満たす最新の安定版を優先する。依存全体の制約により、すべてが個別の最新版になるとは限らない。

開発・ノートブック用は別の1コマンドで導入する：

```powershell
uv add --upgrade --group dev jupyterlab ipykernel ipywidgets nbformat pytest ruff
```

`uv add` が更新する `pyproject.toml` と `uv.lock` は Git 管理する。別の環境での再現は、ユーザーが `uv sync --locked` を実行する。

## 互換性と追加セットアップ

- Graphillion 2.1 はこの Windows / Python 3.15 環境でソースビルドになり、Microsoft Visual C++ 不足で失敗した。全ライブラリを入れる場合は [Microsoft C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) で「C++ によるデスクトップ開発」（MSVC と Windows SDK）を導入し、ターミナルを開き直して上の `uv add` を再実行する。ランタイムの再頒布可能パッケージだけではコンパイラは入らない。コンパイラ導入後の Graphillion / Python 3.15 のビルド成功は未検証。
- Graphillion を後回しにする場合は、上の一括コマンドから `graphillion` だけを除いて実行する。グラフの列挙など Graphillion を使う題材は、導入するまで実行できない。

- Streamlit は `>=1.69.0` を指定する。制約なしの解決で旧版 0.32.0 と Tornado 5.1.1 が選ばれ、ビルドに失敗するケースがあった。古い版への後退を防ぎ、依存条件が衝突する場合は解決エラーとして確認する。この下限を付けた全依存の解決は未検証。SSL のエラー文だけを理由に Python の SSL 設定を変更しない。

- 古い uv は古い Python 配布一覧を持つ。実際に uv 0.10.7 で `3.15` を指定した環境は `3.15.0a6` となり、`packaging` が `builtins.sentinel` を参照してビルドに失敗した。uv を更新し、安定版 `3.15.3` を明示して仮想環境を再作成する。上の確認でアルファ版でないことと `sentinel: True` を確認してから `uv add` を実行する。uv をパッケージ管理ツールで導入した場合は、そのツールで uv を更新する。
- `--frozen` はこの Python とビルド環境の不整合を解決しないため、回避策として使わない。

- サイトの環境例は Python 3.8–3.9 世代。最新版の NetworkX 等では API の変更に合わせてサンプルの修正が必要な場合がある。
- Python 3.15 で全パッケージの依存解決や Windows 用バイナリが揃うことは未検証。解決・ビルドが失敗した場合はエラーに挙がったパッケージを確認し、必要なら Python 3.14 に下げる。その場合は `.python-version` と `requires-python` も合わせて変更する。
- `pydot` の描画には別途 Graphviz 本体、`lkh` の実行には LKH 本体が必要。Python パッケージの導入だけでは揃わない。
- `mypulp` はサイトで紹介されている PuLP のラッパー。Gurobi の全機能を代替するものではない。
- サイトで紹介される商用ツール OptSeq、SCOP の利用環境は上のコマンドに含まない。必要な章で別途確認する。
- インストールが完了しても、全章の実行を保証するものではない。各題材で import・求解・可視化を確認する。

## 導入確認と起動

```powershell
uv run --no-sync --no-managed-python python -c "import gurobipy as gp, highspy; print('Gurobi:', gp.gurobi.version()); print('HiGHS:', highspy.Highs().version())"
uv run --no-sync --no-managed-python jupyter lab
```

JupyterLab の起動には上記の開発用パッケージが必要。エージェントも `uv run` に `--no-sync --no-managed-python` を付け、自動インストールや依存追加は行わない。

## Gurobi のライセンス

`gurobipy` の配布には小規模モデル向けの制限付きライセンスが含まれる。これは無料のオープンソース版ではなく、利用条件やモデルサイズの制限がある。より大きな問題を解く場合は、利用資格に合ったライセンスを別途設定する。ライセンス情報は Git に含めない。

## 参照先

- [opt100 の動作環境・ライブラリ一覧](https://scmopt.github.io/opt100//)
- [Python 最新版](https://www.python.org/downloads/)

- [Gurobi Python のインストール](https://support.gurobi.com/hc/en-us/articles/360044290292-How-do-I-install-Gurobi-for-Python)
- [Gurobi 制限付きライセンス](https://support.gurobi.com/hc/en-us/articles/360051597492-How-do-I-resolve-a-Model-too-large-for-size-limited-Gurobi-license-error)
- [HiGHS Python パッケージ](https://pypi.org/project/highspy/)
- [uv プロジェクト作成](https://docs.astral.sh/uv/concepts/projects/init/)
