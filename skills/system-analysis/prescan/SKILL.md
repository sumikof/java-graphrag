---
name: system-analysis/prescan
description: L0 プリスキャンを実行する。決定的処理のみで Neo4j 集計、エントリーポイント列挙、ドメイン分類、機能グルーピングを行う。`graphrag.py analyze init` の内部で自動的に呼ばれる。
---

# Prescan (L0)

`graphrag.py analyze init` が内部で `analysis.prescan.Prescan` を実行する。
このスキル自体は `init` を発火させるだけ。

## 手順

1. `PYTHONPATH=. .venv/bin/python3 graphrag.py analyze init [--scope-domain X]` を実行。
2. 標準出力に出る `run_id` を呼び出し元（オーケストレータ）に返す。

## 出力

- `analysis_run` 1 行
- `domain` 行（パッケージ階層から自動分類）
- `feature` 行（クラス単位）
- `entrypoint` 行（Soot 由来）
- `section` の pending 行（テンプレートの観点コード × 対象数）
