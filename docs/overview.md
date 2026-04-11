# システム概要

## 目的

大規模エンタープライズJavaプロジェクトのソースコード・DB定義・仕様書を統合したナレッジグラフを構築し、自然言語による影響調査・仕様理解・リアーキテクチャ支援を行うGraphRAGシステム。

## 解決する課題

| 課題 | 本システムでの解決策 |
|------|-----------------|
| grepでは見落しが発生する影響調査 | ベクトル検索 + 呼び出しグラフ探索で網羅 |
| コードと仕様書の乖離・属人化 | ドキュメントノードと実装ノードをリンク |
| リアーキテクチャ時の依存関係の把握困難 | Neo4jグラフで可視化・定量分析 |

## アーキテクチャ全体図

```
【入力】
  Javaソース(.java) → Tree-sitter解析器 ─┐
  バイトコード(.class/.jar) → Soot解析器 ─┤
  DDL(.sql) → SQLパーサー ────────────────┤→ GraphBuilder → Neo4j
  設計書・Jira等 → ドキュメント解析器 ───┘         ↑
                                            EmbeddingService

【クエリ】
  自然言語 → SemanticSearch → GraphTraversal → LLMReporter → 影響調査レポート
```

## 技術スタック

| 役割 | 技術 |
|------|------|
| グラフDB / ベクトルストア | Neo4j 5.x |
| Java静的解析 | Tree-sitter + tree-sitter-java |
| バイトコード解析 | Soot 4.x |
| SQL解析 | sqlglot |
| Embedding / LLM | OpenAI API（Azure/プライベート対応） |
| REST API | FastAPI |
| 言語 | Python 3.11+ |
