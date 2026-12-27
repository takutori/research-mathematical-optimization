# Claude Code

以下の共通ルールを読み込み、遵守する。

@AGENTS.md

共有設定は `.claude/settings.json`。個人設定は `.claude/settings.local.json` に置く。

## コマンドの実行

不要な承認待ちを避けるため、次のように実行する。

- リポジトリのルートから相対パスで実行する。`cd` が必要なら単独で実行し、`git` など他のコマンドとつなげない。
- Python は `uv run --no-sync --no-managed-python python ...` で実行する。
- 一つの呼び出しに多くのコマンドや変数代入をまとめない。
