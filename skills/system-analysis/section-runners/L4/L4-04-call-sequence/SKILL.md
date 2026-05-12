---
name: system-analysis/section-runners/L4/L4-04-call-sequence
description: L4 エントリーポイントの処理シーケンス（OUTGOING呼出グラフ）を整形して詳細設計書の章を生成する。
---

# Section Runner: L4-04 処理シーケンス

## 入力

オーケストレータが渡す JSON:

```json
{
  "section": {"id": "...", "section_code": "L4-04-call-sequence",
              "target_kind": "entrypoint", "target_id": "ep_...", "level": "L4"},
  "context": {
    "target": {"signature": "...", "kind": "http_api", "neo4j_node_id": "..."},
    "call_chains": [{"chain": ["..."], "depth": N}, ...],
    "output_schema_ref": "references/prompt-output-schema.md"
  }
}
```

## 手順

1. `context.call_chains` を読み、重複チェインを除去し、深さ順にソートする。
2. 呼出チェインが空の場合は「呼出グラフ未生成（Soot 解析未実行か到達不能）」と明記する。
3. 必要に応じてエントリーポイントの実ソースコードを `analysis.source_reader` で参照する:
   - ファイルパスは Neo4j の Method ノードの `source_path` プロパティから取得（`neo4j_views.list_classes` または Cypher で取れる）。
4. content_md を `references/prompt-output-schema.md` の構造に従って生成。
   - 「### 詳細」では呼出チェインを **Mermaid sequence diagram** または **箇条書きツリー** で表現。
   - 「### 根拠」には各メソッドの `method::...` を `[neo4j]` 引用として記載。
5. summary_md は 200〜400字でチェインの要旨と最深到達層を要約。
6. evidences 配列を組み立てる（チェイン上のメソッドノードを最大10件）。
7. `graphrag.py analyze record <run_id> --payload <tmp.json>` で記録。

## 出力

`record` コマンドへ渡す JSON ペイロード（`references/prompt-output-schema.md` のフォーマットを厳守）。

## 改善ポイント

- 深さの調整: `analysis.aspects.l4_04_call_sequence.build_context` の `depth=4` を上げる/下げる。
- DBアクセス・外部連携の交差は別観点 (`L4-05`, `L4-07`) で扱う。本観点はチェイン構造のみに集中する。
