# このリポジトリについて

数理最適化を勉強するためのリポジトリです。

## フォルダ構成

- 学習に使う本や論文の情報は `document/reference/` にまとめる。
- 学習対象ごとのプロジェクトは `work/YYYY-MM-DD_NN_<プロジェクト名>/` に置く。日付は作成日の現地日付、NN は日ごとに `00` から始まる2桁の連番とする。同日の既存番号を確認して最大値の次を使う。後日再開するときは元の名前を維持する。
  - 例：`2026-12-27_00_base_shortest_path`、`2026-12-27_01_rcsp_plate_order`。
  - `problem_statement.md`: 問題設定、業務要件、入力データの説明、出典。演習の問題文にはこのファイル名を使う。
  - `formulation.md`: 数式化、業務要件との対応、具体例による検算。
  - `solution_method.md`: 解法候補の比較、採用理由、正しさと適用範囲。
  - `evaluation.md`: 計算時間・結果・インフィージブルの検証条件、結果、適用限界。
  - `src/`: 実装コード。
  - `test/`: 自動テスト。
  - `img/`: 問題設定や業務の説明に使う画像。
  - `output/`: 解の明細、最適案の図、検証結果の表とグラフなど、求解と検証の出力物のみ。
  - `notebook/`: 学習・実験用のノートブック。全セルを順に実行し、出力付きで保存する。
- 覚えておきたいことや、他の問題でも使える知識は `document/knowledge/` にまとめる。

## コード規約

実装・テストの作成や変更時は [コード規約](document/coding_standards.md) を読む。

## 共通スキル

| スキル名・共通手順 | 使う場面 | Codex | Claude Code |
| --- | --- | --- | --- |
| [optimization-case-study](document/skills/optimization-case-study.md) | 問題設定 → 数式化 → 解法検討 → 実装 → 実験の全体進行と再開 | `$optimization-case-study` | `/optimization-case-study` |
| [optimization-formulation](document/skills/optimization-formulation.md) | 業務要件の数式化と検算 | `$optimization-formulation` | `/optimization-formulation` |
| [optimization-method](document/skills/optimization-method.md) | 解法とライブラリの比較、正しさの説明 | `$optimization-method` | `/optimization-method` |
| [optimization-implementation](document/skills/optimization-implementation.md) | 求解、テスト、可視化、ノートブックの実行 | `$optimization-implementation` | `/optimization-implementation` |
| [optimization-evaluation](document/skills/optimization-evaluation.md) | 条件を変えた検証。計算時間、結果、インフィージブルの評価 | `$optimization-evaluation` | `/optimization-evaluation` |

- 具体的な指示は `document/skills/<スキル名>.md` に集約する。該当するスキルを使うときは共通手順を読む。
- Codex の `.agents/skills/<スキル名>/SKILL.md` と Claude Code の `.claude/skills/<スキル名>/SKILL.md` には、名前、使う場面、共通手順への導線を置く。
- スキルを追加・変更・削除するときは、共通手順、両方の入口、この一覧の整合性を確認する。

## 学習で注目すること

- ユーザーは数理科出身。説明の簡略化より数学的な正確さを優先し、定理の前提・適用範囲や必要条件・十分条件を区別する。
- 数式の書式や、変数・パラメータ・集合・添字などに使う記号は、現在学習している書籍の表記に従う。
- 問題ケースの判定：現実の課題がどの最適化問題に当たるか、変数・目的・制約などの特徴から判断できるようにする。
- インフィージブルへの対処：実行不能の原因を調べ、データや制約の確認、矛盾の特定、制約の緩和などを学ぶ。
- 計算速度の改善：定式化、問題の構造、アルゴリズム、ソルバー設定などによる改善を学ぶ。
- 書籍に載っていない内容も必要に応じて調べ、出典とともに知識として残す。

## Git の運用

- 原則 `develop` から作業ブランチを作り、変更は `develop` に集約する。
- ブランチ名は `feature/<内容>` を基本とし、`fix/`、`docs/`、`chore/` なども使ってよい。
- エージェントは意味のある作業の区切りで、こまめに自律的にコミットする。コミットごとの確認は不要。
- コミット前に差分と必要な検証を確認し、作業に関係する変更だけを含める。
- 通常の `git push` と `gh` は利用してよい。強制 push や他者の変更の破棄は明示的な指示なしに行わない。

## 環境

- ライブラリのインストール・更新は禁止。間接実行や自動インストールも行わず、不足する依存は報告する。
