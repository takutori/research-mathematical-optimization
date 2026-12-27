# Python 環境

Python 3.13 と uv を使用する。ライブラリのインストールはユーザーが行う。

## 初回セットアップ（PowerShell）

リポジトリのルートで実行する。`.venv` が作成済みなら仮想環境作成は不要。

```powershell
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.cache/uv'
uv venv --python 3.13 --no-python-downloads
uv add gurobipy highspy
```

主に Gurobi の Python API `gurobipy` を使う。無料のオープンソースソルバーとして HiGHS の Python API `highspy` も導入する。両者の API は異なるため、コードはそのまま置き換えられない。

必要になったら追加する学習用パッケージ：

```powershell
uv add numpy pandas matplotlib networkx
uv add --group dev jupyterlab ipykernel pytest ruff
```

`uv add` が更新する `pyproject.toml` と `uv.lock` は Git 管理する。別の環境での再現は、ユーザーが `uv sync --locked` を実行する。

## 導入確認と起動

```powershell
uv run --no-sync --no-managed-python python -c "import gurobipy as gp, highspy; print('Gurobi:', gp.gurobi.version()); print('HiGHS:', highspy.Highs().version())"
uv run --no-sync --no-managed-python jupyter lab
```

JupyterLab の起動には上記の開発用パッケージが必要。エージェントも `uv run` に `--no-sync --no-managed-python` を付け、自動インストールや依存追加は行わない。

## Gurobi のライセンス

`gurobipy` の配布には小規模モデル向けの制限付きライセンスが含まれる。これは無料のオープンソース版ではなく、利用条件やモデルサイズの制限がある。より大きな問題を解く場合は、利用資格に合ったライセンスを別途設定する。ライセンス情報は Git に含めない。

## 参照先

- [Gurobi Python のインストール](https://support.gurobi.com/hc/en-us/articles/360044290292-How-do-I-install-Gurobi-for-Python)
- [Gurobi 制限付きライセンス](https://support.gurobi.com/hc/en-us/articles/360051597492-How-do-I-resolve-a-Model-too-large-for-size-limited-Gurobi-license-error)
- [HiGHS Python パッケージ](https://pypi.org/project/highspy/)
- [uv プロジェクト作成](https://docs.astral.sh/uv/concepts/projects/init/)
