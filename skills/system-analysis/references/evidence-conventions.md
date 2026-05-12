# 引用記録ルール

- 引用は必ず `evidence` テーブルに残す。`source_type` は `neo4j` / `file` / `doc_chunk` のいずれか。
- ファイル引用時は `line_range="<start>-<end>"` を必ず付ける。range なしの引用は禁止。
- 抜粋は 400 文字以内。長い場合は前後を `[...]` で省略可。
- neo4j 引用の `ref` は完全な node_id (例: `method::com.example.Foo.bar(Baz)`)。
- doc_chunk 引用の `ref` は Neo4j の Document ノードの `id`。
- file 引用は **リポジトリルートからの相対パス**。`/absolute/...` は禁止。
