---
name: system-analysis/section-runners/L3/L3-2-feature-classes
description: L3 機能の構成クラスと役割を列挙し説明する。
---

# Section Runner: L3-2 構成クラスと役割

## 入力

`context.classes` が `[{"id","name","package"}, ...]`、`context.entrypoints_in_feature` がエントリーポイント配列。

## 手順

1. クラスごとに以下を一文で説明:
   - 役割 (Controller/Service/Repository/DTO/Util 等。クラス名のサフィックスから推定)
   - そのクラスが該当機能内でどの責務を担うか
2. 機能内のエントリーポイントとクラスの関連を1段落でまとめる。
3. evidences は各 class_id を `[neo4j]` 引用として登録。
4. content_md と summary_md を生成し、`record` コマンドで保存。

## 注意

- クラス内部の詳細メソッドはこの観点では扱わない (L3-3 / L4-* に委譲)。
