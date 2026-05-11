---
name: system-analysis/section-runners/L2/L2-3-domain-entrypoints
description: L2 ドメインが提供するエントリーポイントを一覧化する。
---

# Section Runner: L2-3 ドメインのエントリーポイント

## 入力

`context.entrypoints` が `[{"id","signature","kind","feature_id"}, ...]`、
`context.entrypoint_count_by_kind` に種別ごと件数。

## 手順

1. 種別 (`kind`) ごとにグルーピングしてテーブル形式で列挙。
2. 件数サマリを「### 要旨」に書く。
3. evidences は各エントリーポイントのメソッド node_id を登録。
4. record で保存。
