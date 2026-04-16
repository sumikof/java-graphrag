# グラフ意味的類似度機能 設計書

- **ID**: 2026-04-16-graph-semantic-similarity
- **作成日**: 2026-04-16
- **ステータス**: Draft (ユーザーレビュー待ち)

---

## 1. ゴールと成功条件

### 目的
ナレッジグラフのノード間で意味的類似度を扱えるようにし、「店 / 支店 / mise / branch」のように**同じ業務概念を指す多言語・多表現の要素を横断的に調査できる**状態にする。具体的には次の 2 点を解決する:

1. 現状、**Table ノードには embedding が付与されておらず**、`python graphrag.py query "店"` ではテーブル関連の検索結果が漏れる。
2. 現状のセマンティック検索はテキストクエリ起点のみで、**既存ノードを起点に「似ているノード」を返す API が無い**。「`SHOP_MST` に似た他のテーブルは？」という調査ができない。

あわせて、Class ノードの embedding テキストが `name + package + annotations` しか含んでおらず日本語 Javadoc が無視されている問題も修正する。

### スコープ

1. **Table ノードを embed 対象に追加** (Task 1)
   - `schema_setup.py` の `_VECTOR_INDEXES` に Table を追加
   - `ingestion_pipeline.py` に `_table_text()` を追加し、ingestion 時に embed
   - `semantic_search.py` の `INDEX_MAP` に Table を追加
   - CLI `query --types` の choices に `Table` を追加
2. **Class embedding に Javadoc を含める** (Task 2)
   - `ClassNode` に `javadoc: Optional[str]` フィールド追加
   - `TreeSitterAnalyzer` でクラス直前の Javadoc を抽出
   - `_class_text()` が `node.javadoc` を連結
3. **ノード ↔ ノード類似度 API** (Task 3)
   - `SemanticSearch.find_similar_nodes(node_id, top_k)` メソッドを新設
   - 同一ラベル内のみ検索 (クロスタイプ非対応)
   - 自己除外、エラー時は `ValueError`
4. **CLI `query --similar-to NODE_ID`** (Task 4)
   - 既存 `query` サブコマンドに `--similar-to` を追加
   - `question` 位置引数を `nargs="?"` に変更
   - `question` と `--similar-to` は排他（両方不可 / 両方無しエラー）
   - JSON 出力は `similar_to` フィールドを追加

### スコープ外

- `SIMILAR_TO` エッジのマテリアライズ（ノード間類似度の事前計算・永続化）。将来オフラインジョブとして別途追加可能
- `DomainConcept` ノードの生成とマッピング (`MAPS_TO` エッジ)
- クロスタイプ類似度（例: Table 起点で Method を検索）。ユーザー要望 D2 により対象外
- LLM レポート生成ロジックの変更
- 既存 embedding モデル・次元数・バッチサイズの変更
- 既存 embed 済み 5 ノード種 (Method/Class/Column/Document/Variable) のテキスト構成見直し（Class の Javadoc 追加を除く）

### 成功条件

1. `python graphrag.py setup` 実行後、Neo4j に `vector_table_embedding` インデックスが作成されている
2. `python graphrag.py ingest --ddl-dir ...` 実行後、Table ノードに `embedding` プロパティ（1536 次元）が設定されている
3. `python graphrag.py query "店"` で Table ノードも検索結果に含まれる
4. `python graphrag.py query --similar-to SHOP_MST --top-k 5` が起点ノードを除外した同一ラベルの類似ノード上位 5 件を返す
5. `python graphrag.py query` (引数無し) および `python graphrag.py query "foo" --similar-to bar` は終了コード 1 でエラーメッセージを表示
6. ClassNode に Javadoc があれば `_class_text()` の出力にその内容が含まれる
7. 既存のユニットテストが全てパスする
8. 新規テスト (Task 1〜4 それぞれのテスト) が全てパスする

---

## 2. アーキテクチャとコンポーネント

### 全体図

```
┌─ 取り込み経路 (Task 1, 2) ─────────────────────────────────┐
│                                                              │
│  TreeSitterAnalyzer                                          │
│    └─ class_declaration 直前の /** ... */ を抽出   [Task 2] │
│       → ClassNode.javadoc にセット                           │
│                                                              │
│  IngestionPipeline.run()                                     │
│    Step 5: embed & upsert                                    │
│      Class    → _class_text (name+pkg+anno+javadoc) [Task 2]│
│      Method   → _method_text (既存)                          │
│      Variable → _variable_text (既存)                        │
│      Table    → _table_text  (physical+logical+comment)     │
│                 + embed + upsert                    [Task 1]│
│      Column   → _column_text (既存)                          │
│      Document → _document_text (既存)                        │
│                                                              │
│  schema_setup._VECTOR_INDEXES                                │
│    += ("Table", "embedding")                        [Task 1]│
└──────────────────────────────────────────────────────────────┘

┌─ クエリ経路 (Task 3, 4) ───────────────────────────────────┐
│                                                              │
│  graphrag.py cmd_query                                       │
│    分岐:                                                     │
│      question あり       → SemanticSearch.search()           │
│      --similar-to あり   → SemanticSearch.find_similar_nodes │
│                            (+ 既存の GraphTraversal)  [Task 4]│
│      両方無し / 両方あり → エラー終了                       │
│                                                              │
│  SemanticSearch.find_similar_nodes(node_id, top_k)  [Task 3]│
│    1) 起点ノードの label + embedding を取得                  │
│    2) INDEX_MAP[label] でインデックス名を解決                │
│    3) db.index.vector.queryNodes(index, k+1, embedding)      │
│    4) node.id <> $node_id フィルタ & LIMIT top_k             │
│    5) SearchResult のリストを返す                            │
│                                                              │
│  SemanticSearch.INDEX_MAP                                    │
│    += "Table": "vector_table_embedding"             [Task 1]│
└──────────────────────────────────────────────────────────────┘
```

### 変更ファイル一覧

| # | ファイル | 変更 | タスク |
|---|---|---|---|
| 1 | `graph/schema_setup.py` | `_VECTOR_INDEXES` に `("Table", "embedding")` 追加 | Task 1 |
| 2 | `pipeline/ingestion_pipeline.py` | `_table_text()` 追加、Step 5 で Table 用 `_embed_nodes` 呼び出し | Task 1 |
| 3 | `query_engine/semantic_search.py` | `INDEX_MAP` に Table 追加 | Task 1 |
| 4 | `graphrag.py` | `query --types` の choices に `"Table"` 追加 | Task 1 |
| 5 | `graph/models.py` | `ClassNode.javadoc: Optional[str] = None` 追加 | Task 2 |
| 6 | `analyzers/treesitter_analyzer.py` | クラス Javadoc 抽出 | Task 2 |
| 7 | `pipeline/ingestion_pipeline.py` | `_class_text()` で `node.javadoc` を連結 | Task 2 |
| 8 | `query_engine/semantic_search.py` | `find_similar_nodes()` メソッド新設 | Task 3 |
| 9 | `graphrag.py` | `query` サブコマンド: `question` を `nargs="?"`、`--similar-to` 追加、`cmd_query` で排他分岐 | Task 4 |
| 10 | `tests/unit/test_schema_setup.py` | Table ベクトルインデックス作成の assert 追加 | Task 1 |
| 11 | `tests/unit/test_ingestion_pipeline.py` | `_table_text` テスト、Table embed 検証、embedder 返却数の調整 | Task 1 |
| 12 | `tests/unit/test_ingestion_pipeline.py` | `_class_text` に Javadoc 含有の新テスト | Task 2 |
| 13 | `tests/unit/test_treesitter_analyzer.py` | クラス Javadoc 抽出テスト | Task 2 |
| 14 | `tests/unit/test_semantic_search.py` | `TestFindSimilarNodes` クラス追加 | Task 3 |
| 15 | `tests/unit/test_graphrag_cli.py` | `--similar-to` パース＆排他検証 | Task 4 |

本番コード 6 ファイル（うち 2 ファイルは複数タスクで触る）、テスト 4 ファイル。新規モジュール無し。

---

## 3. 詳細設計

### 3.1 Task 1: Table ノードの embedding 対応

#### 3.1.1 `graph/schema_setup.py`

```python
_VECTOR_INDEXES = [
    ("Method", "embedding"),
    ("Column", "embedding"),
    ("Document", "embedding"),
    ("Variable", "embedding"),
    ("Class", "embedding"),
    ("Table", "embedding"),   # NEW
]
```

インデックス名は既存の命名規則に従い `vector_table_embedding`、cosine 類似度、1536 次元（`setup_schema` 引数の `embedding_dimensions` をそのまま使用）。`CREATE VECTOR INDEX ... IF NOT EXISTS` で冪等。

#### 3.1.2 `pipeline/ingestion_pipeline.py`

`_table_text()` を追加:

```python
def _table_text(self, node) -> str:
    """Text for embedding a TableNode:
    "{physical_name} {logical_name or ''} {comment or ''}" """
    parts = [node.physical_name]
    if node.logical_name:
        parts.append(node.logical_name)
    if node.comment:
        parts.append(node.comment)
    return " ".join(p for p in parts if p)
```

`run()` の Step 5 の Table ブロックを変更:

```python
if all_tables:
    self._embed_nodes(all_tables, self._table_text)  # NEW
    self._builder.batch_upsert_nodes(all_tables, "Table")
```

他の `_column_text` 等と同じパターンで、空文字列は除外する。

#### 3.1.3 `query_engine/semantic_search.py`

```python
INDEX_MAP = {
    "Method": "vector_method_embedding",
    "Document": "vector_document_embedding",
    "Column": "vector_column_embedding",
    "Variable": "vector_variable_embedding",
    "Class": "vector_class_embedding",
    "Table": "vector_table_embedding",   # NEW
}
```

#### 3.1.4 `graphrag.py`

```python
p_query.add_argument("--types", nargs="+", metavar="TYPE",
    choices=["Method", "Document", "Column", "Variable", "Class", "Table"],
    help="検索対象のノード種別（指定しない場合は全種別）")
```

### 3.2 Task 2: Class embedding に Javadoc を含める

#### 3.2.1 `graph/models.py`

```python
class ClassNode(GraphNode):
    name: str
    qualified_name: str
    type: str
    file_path: str
    package: str
    annotations: list[str] = []
    implements: list[str] = []
    extends: Optional[str] = None
    source_hash: Optional[str] = None
    javadoc: Optional[str] = None   # NEW
```

デフォルト `None` で後方互換。既存 DB 内ノードは再 ingest 時に自動で更新される（`batch_upsert_nodes` は `SET n += $props` なので存在しないキーは追加、既存キーは上書き）。

#### 3.2.2 `analyzers/treesitter_analyzer.py`

既存の Method Javadoc 抽出ヘルパがあればそれを流用。無ければ以下の挙動のローカル関数を用意する:

- tree-sitter の `class_declaration` ノードの直前の兄弟 (`prev_sibling`) が `block_comment` かつ内容が `/**` で始まる場合のみ抽出対象
- 抽出文字列は次のようにノーマライズ:
  - 先頭の `/**` と末尾の `*/` を削除
  - 各行先頭の空白 + `*` + 空白 パターン (`r"^\s*\*\s?"`) を削除
  - 改行をスペースに置換
  - 連続する空白を 1 つに圧縮
- 該当なしの場合は `None`

#### 3.2.3 `pipeline/ingestion_pipeline.py`

```python
def _class_text(self, node) -> str:
    parts = [node.name, node.package]
    if node.annotations:
        parts.append(" ".join(node.annotations))
    if node.javadoc:
        parts.append(node.javadoc)
    return " ".join(p for p in parts if p)
```

### 3.3 Task 3: ノード ↔ ノード類似度 API

#### 3.3.1 メソッドシグネチャ

```python
def find_similar_nodes(
    self, node_id: str, top_k: int = 10
) -> list[SearchResult]:
    """Return top_k most similar nodes to the given node.

    Searches only within the same label as the query node. The query node
    itself is excluded from results. Results are sorted by score descending.

    Raises:
        ValueError: if the node is not found, has no embedding, or its
                    label is not in INDEX_MAP.
    """
```

#### 3.3.2 実装フロー

```python
def find_similar_nodes(self, node_id, top_k=10):
    # 1. Fetch the source node's label + embedding
    rows = self._client.run_query(
        "MATCH (n {id: $id}) "
        "RETURN labels(n)[0] AS label, n.embedding AS embedding",
        {"id": node_id},
    )
    if not rows:
        raise ValueError(f"Node not found: {node_id}")
    label = rows[0]["label"]
    embedding = rows[0]["embedding"]
    if label not in self.INDEX_MAP:
        raise ValueError(
            f"Label '{label}' is not indexed. Valid: {list(self.INDEX_MAP)}"
        )
    if not embedding:
        raise ValueError(f"Node '{node_id}' has no embedding")

    # 2. Query the vector index, fetch one extra to allow self-exclusion
    index_name = self.INDEX_MAP[label]
    cypher = (
        f"CALL db.index.vector.queryNodes('{index_name}', $k_plus_one, $embedding) "
        "YIELD node, score "
        "WHERE node.id <> $node_id "
        "RETURN node.id AS node_id, score, labels(node)[0] AS node_type, "
        "properties(node) AS props "
        "LIMIT $top_k"
    )
    rows = self._client.run_query(
        cypher,
        {"k_plus_one": top_k + 1, "embedding": embedding,
         "node_id": node_id, "top_k": top_k},
    )
    results = [
        SearchResult(
            node_id=row["node_id"],
            node_type=row["node_type"],
            score=row["score"],
            properties=row.get("props", {}),
        )
        for row in rows
    ]
    results.sort(key=lambda r: r.score, reverse=True)
    return results
```

インデックス名は `INDEX_MAP` からの既知定数のみで、ユーザー入力は全てパラメータバインド (`$k_plus_one`, `$embedding`, `$node_id`, `$top_k`)。既存 `search()` と同じ安全性。

### 3.4 Task 4: CLI `--similar-to`

#### 3.4.1 パーサー変更

```python
p_query.add_argument("question", nargs="?", default=None,
    help="調査したい内容を自然言語で入力してください "
         "(--similar-to と排他)")
p_query.add_argument("--similar-to", metavar="NODE_ID", default=None,
    help="指定ノードに類似する同一ラベルのノードを検索します "
         "(question と排他)")
```

`--types` の help に「`--similar-to` 指定時は無視されます」を追記。

#### 3.4.2 `cmd_query` の分岐

```python
def cmd_query(args):
    # 排他検証
    if args.question is None and args.similar_to is None:
        print("エラー: question または --similar-to のいずれかを指定してください",
              file=sys.stderr)
        sys.exit(1)
    if args.question is not None and args.similar_to is not None:
        print("エラー: question と --similar-to は同時に指定できません",
              file=sys.stderr)
        sys.exit(1)

    ...
    # 1. セマンティック検索 or ノード類似検索
    if args.similar_to is not None:
        try:
            seed_results = searcher.find_similar_nodes(
                args.similar_to, top_k=args.top_k,
            )
        except ValueError as e:
            print(f"エラー: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        seed_results = searcher.search(
            args.question, node_types=args.types, top_k=args.top_k,
        )
    ...
```

以降のグラフ探索・LLM レポート生成は既存ロジックをそのまま通す。出力フォーマットも既存と同じで、ヘッダ行だけ `"セマンティック検索ヒット"` を `"類似ノード"` に変える。

#### 3.4.3 JSON 出力

```python
output = {
    "question": args.question,            # None の可能性あり
    "similar_to": args.similar_to,        # NEW: None の可能性あり
    "report": report,
    "seed_nodes": seed_nodes_dicts,
    ...
}
```

---

## 4. データフロー

### 取り込みフロー (例: DDL + Java ソース)

```
DDL
  ↓ DDLAnalyzer
TableNode + ColumnNode (embedding=None)
  ↓ _table_text / _column_text           [Task 1 で Table も対象に]
EmbeddingService.embed_batch
  ↓
TableNode / ColumnNode (embedding=[float×1536])
  ↓ GraphBuilder.batch_upsert_nodes
Neo4j (Table / Column nodes with embedding property)
  ↓
vector_table_embedding / vector_column_embedding (自動更新)
```

### 類似検索フロー (例: `query --similar-to SHOP_MST`)

```
CLI --similar-to SHOP_MST
  ↓
SemanticSearch.find_similar_nodes("SHOP_MST", top_k=10)
  ↓ MATCH (n {id: "SHOP_MST"}) RETURN labels(n)[0], n.embedding
label="Table", embedding=[...]
  ↓ CALL db.index.vector.queryNodes('vector_table_embedding', 11, [...])
[SHOP_MST(1.0), BRANCH_MST(0.91), STORE_MST(0.88), ...]
  ↓ WHERE node.id <> 'SHOP_MST' LIMIT 10
[BRANCH_MST(0.91), STORE_MST(0.88), ...]
  ↓
SearchResult リスト
  ↓ cmd_query の後続処理 (GraphTraversal, LLMReporter)
  ↓
ユーザー出力 (通常 or JSON)
```

---

## 5. エラー処理

| シナリオ | 発生箇所 | 処理 |
|---|---|---|
| `--similar-to` 指定ノードが DB に無い | `find_similar_nodes` | `ValueError("Node not found: ...")` → CLI で捕捉、終了コード 1 |
| ノードの `embedding` プロパティが未設定 | `find_similar_nodes` | `ValueError("... has no embedding")` |
| ノードのラベルが未 index（例: `DomainConcept`） | `find_similar_nodes` | `ValueError("Label '...' is not indexed...")` |
| `question` と `--similar-to` 両方指定 | `cmd_query` | stderr にエラー、終了コード 1 |
| `question` と `--similar-to` 両方未指定 | `cmd_query` | stderr にエラー、終了コード 1 |
| Table に embedding があるが Neo4j のベクトルインデックス未作成 (`setup` 忘れ) | `search()` / `find_similar_nodes()` | `db.index.vector.queryNodes` が Neo4j エラー → 既存例外伝搬 (変更なし) |
| Javadoc 抽出失敗（パース失敗など） | `treesitter_analyzer` | ログ警告して `javadoc=None` にフォールバック、解析全体は続行 |

---

## 6. テスト戦略

既存の `feedback_env_and_mocks.md` 方針に従い、**全テストを hermetic** にする。`Neo4jClient` / `EmbeddingService` / `SootAnalyzer` / `TreeSitterAnalyzer` は `MagicMock` で差し替え、`.env` やネットワークには一切依存しない。

### Task 1 テスト

- **`tests/unit/test_schema_setup.py`**
  - 実行された CREATE 文の中に `vector_table_embedding` が含まれる（既存パターンと同じ mock session で assert）
  - 実行されたベクトルインデックス数が 6 (既存 5 + Table)

- **`tests/unit/test_ingestion_pipeline.py`**
  - `TestTextFunctions::test_table_text_*`: physical only / logical あり / comment あり / 全要素空の除外
  - `TestEmbedding::test_embed_nodes_called_for_tables`: DDL 経由で Table が生成されたとき `embed_batch` が呼ばれ、`batch_upsert_nodes(..., "Table")` の前に実行される
  - 既存 `TestDDLAnalysis::test_run_calls_ddl_analyzer_when_ddl_dir_set` 等の embedder 返却値数を調整（Table も embed 対象になったため）

### Task 2 テスト

- **`tests/unit/test_treesitter_analyzer.py`**
  - `test_class_javadoc_extracted`: `/** Foo class. */\nclass Foo {}` の `Foo` の `javadoc == "Foo class."`
  - `test_class_without_javadoc`: Javadoc 無しなら `javadoc is None`
  - `test_class_line_comment_ignored`: 直前が `// foo` (単行 or `/* ... */` だけで `**` 無し) なら `None`
  - `test_class_javadoc_multiline_normalized`: 複数行 Javadoc の改行が 1 つのスペースに正規化される

- **`tests/unit/test_ingestion_pipeline.py`**
  - `TestTextFunctions::test_class_text_includes_javadoc`: `node.javadoc = "Foo class."` → text に含まれる
  - `TestTextFunctions::test_class_text_without_javadoc_still_works`: `javadoc=None` で従来どおり動く

### Task 3 テスト

- **`tests/unit/test_semantic_search.py`** に `TestFindSimilarNodes` クラスを追加
  - `test_returns_results_for_valid_node`: モック Neo4jClient が label/embedding → 結果を返し、自己除外された SearchResult が返る
  - `test_raises_if_node_not_found`: 最初の `run_query` が空 → `ValueError`
  - `test_raises_if_no_embedding`: embedding が `None` → `ValueError`
  - `test_raises_if_label_not_indexed`: label が `"DomainConcept"` → `ValueError`
  - `test_results_sorted_by_score_desc`: スコア降順で返る
  - `test_top_k_plus_one_fetched`: vector クエリに `top_k + 1` が渡される

### Task 4 テスト

- **`tests/unit/test_graphrag_cli.py`**
  - `test_query_parser_accepts_similar_to`: `build_parser()` が `query --similar-to X` を受理
  - `test_query_question_optional`: `query` を位置引数無しでパースしてもエラーにならない（parser レベル）
  - `test_cmd_query_errors_when_both_missing`: `cmd_query` で `question=None` かつ `similar_to=None` → `sys.exit(1)`
  - `test_cmd_query_errors_when_both_given`: `question="x"` かつ `similar_to="y"` → `sys.exit(1)`
  - `test_cmd_query_calls_find_similar_when_similar_to_given`: `SemanticSearch.find_similar_nodes` が呼ばれ、`search` は呼ばれない

### 回帰

- 既存の全ユニットテストが変更後もパスすること
- `test_graphrag_cli.py` の既存 `cmd_query` テストは `question` 必須前提で書かれている可能性があるため、`nargs="?"` 化に合わせて必要なら調整（既存テスト保護が崩れないことを確認）

---

## 7. タスク分解と依存関係

| Task | 内容 | 依存 | 変更ファイル数 (本体+テスト) |
|---|---|---|---|
| **Task 1** | Table embedding 対応 | なし | 4 + 2 |
| **Task 2** | Class javadoc 対応 | なし | 3 + 2 |
| **Task 3** | `find_similar_nodes()` 新設 | なし | 1 + 1 |
| **Task 4** | CLI `--similar-to` | **Task 3** | 1 + 1 |

Task 1 / 2 / 3 は完全に並行実装可能。Task 4 のみ Task 3 完了後に着手。各タスクは独立した PR / コミットとして成立し、テストも各タスク内で完結する（一部の既存テスト調整は該当タスクのコミット内で対応）。

---

## 8. 未解決事項

- `TreeSitterAnalyzer` 側で既存の Method Javadoc 抽出ヘルパが存在するかは Task 2 実装時に確認。存在すれば再利用、無ければ Task 2 スコープ内でローカル関数を 1 つ追加する（どちらでも Task 2 に閉じるのでリスクなし）。
- `test_graphrag_cli.py` の既存 `cmd_query` テストが位置引数 `question` を必須前提にしているかは Task 4 実装時に確認し、必要なら同コミットで追従修正する。

---

## 9. 参照

- 関連ファイル: `graph/schema_setup.py`, `graph/models.py`, `pipeline/ingestion_pipeline.py`, `query_engine/semantic_search.py`, `graphrag.py`, `analyzers/treesitter_analyzer.py`
- 既存設計: `DESIGN.md` §3.1 (ノード定義), §3.3 (Neo4j インデックス定義)
- 関連要望元: ユーザー要望「店/支店/mise/branch のような多言語・多表現要素を横断調査できるように、ノードとエッジに意味的距離を持たせてほしい」（`--similar-to` がノードに対する距離クエリ、`embedding` プロパティがノードの距離表現。エッジとしての物理マテリアライズは本スコープ外とし将来拡張）
