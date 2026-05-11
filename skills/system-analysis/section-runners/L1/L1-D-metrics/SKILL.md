---
name: system-analysis/section-runners/L1/L1-D-metrics
description: L1 システム規模メトリクスを集計表として出力する。
---

# Section Runner: L1-D システム規模メトリクス

## 入力

`context.neo4j_counts` = `{label: count}`、
`context.run_counts` = `{domains, features, entrypoints}`、
`context.entrypoint_count_by_kind` = `{kind: count}`。

## 手順

1. すべての数値を Markdown 表で提示。
2. 「### 要旨」で「Class N / Method N / API N / バッチ N」など最重要数値を 1 行で表現。
3. evidences は不要 (集計値のため neo4j 由来は impl note として記載するに留める)。
   ただし `[neo4j] query: count_node_labels` のような擬似引用を 1 件残しても良い。
4. record で保存。
