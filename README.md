# research-mathematical-optimization

数理最適化を勉強するリポジトリです。

## 参考資料

学習に使う本や論文の情報は `document/reference/` にまとめます。

- [久保幹雄『Pythonによる実務で役立つ最適化問題100+』](document/reference/久保_Pythonによる実務で役立つ最適化問題.md)

## エージェント

Python 環境の導入方法は [Python 環境](document/python-environment.md)を参照してください。

- `AGENTS.md`: 共通ルールとブランチ・コミット方針。
- `CLAUDE.md`: Claude Code から共通ルールを読み込む入口。
- `.claude/settings.json`: 編集・基本操作・Python 実行・git push・gh の許可とインストールの禁止。
- `.codex/config.toml` / `.codex/rules/project.rules`: 作業領域・ネットワーク設定とコマンドルール。

ルートで `codex` または `claude` を起動します。初回はプロジェクトを信頼する必要があります。管理ポリシーや起動オプションが優先される場合があります。

ライブラリのインストール・更新は禁止し、既存環境を使用します。uv を使う場合は `uv run --no-sync --no-managed-python ...` とし、追加依存を指定しません。コマンドパターンだけでは任意のコードによるインストールを完全には遮断できないため、共通ルールも併用します。
