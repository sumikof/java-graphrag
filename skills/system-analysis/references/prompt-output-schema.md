# 観点プロンプトの共通出力スキーマ

各セクション（観点）の生成は以下の Markdown 構造を厳密に守ること。
オーケストレータが収集したコンテキストJSONを `context` として渡し、
`content_md` と `summary_md` の両方を出力する。

## content_md フォーマット

```markdown
## <観点タイトル>

### 要旨
<3-5行の結論サマリ>

### 詳細
<本文。事実→根拠の順。不明箇所は「不明: 〜のため」と明記>

### 根拠
- [neo4j] node_id: ... — <抜粋>
- [file] src/main/java/.../Foo.java:120-145 — <抜粋>
- [doc] docs/spec/foo.md#section-2 — <抜粋>

### 不明点・未確定事項
- <観点で扱いきれなかったもの>
```

## summary_md フォーマット

200〜400字の散文。要旨と「重要な根拠1〜2件」のみ。
上位層プロンプトで参照される圧縮表現。

## evidences 配列フォーマット

`cmd_record_section` の `evidences` には次の dict を入れる:

```json
{"source_type": "neo4j|file|doc_chunk", "ref": "<node_id|file_path|doc_chunk_id>",
 "line_range": "120-145", "excerpt": "..."}
```
