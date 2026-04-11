# データモデル（グラフスキーマ）

## ノード一覧

| ラベル | 目的 | 主なプロパティ |
|--------|------|-------------|
| `Class` | Javaクラス・インターフェース | `id`, `name`, `package`, `is_interface`, `embedding` |
| `Method` | Javaメソッド | `id`, `signature`, `javadoc`, `embedding` |
| `Variable` | フィールド・ローカル変数 | `id`, `name`, `type_name`, `embedding` |
| `Table` | DBテーブル | `id`, `table_name`, `schema_name` |
| `Column` | DBカラム | `id`, `column_name`, `logical_name`, `data_type`, `embedding` |
| `Document` | 設計書・仕様書・Jiraチケットのチャンク | `id`, `title`, `doc_type`, `chunk_index`, `embedding` |
| `DomainConcept` | 表記ゆれを吸収するドメイン概念 | `id`, `name`, `description` |

ベクトル検索対象ノード: `Method`, `Class`, `Variable`, `Column`, `Document`

## エッジ一覧

| リレーション | 起点 → 終点 | 由来・目的 |
|------------|-----------|---------|
| `DECLARES` | Class → Method / Variable | Tree-sitter: クラスがメソッド/変数を宣言 |
| `CALLS` | Method → Method | Soot: 実行時メソッド呼び出し（ポリモーフィズム解決済み） |
| `READS` | Method → Table / Column | Sootまたは静的解析: SELECT等のDB読み込み |
| `WRITES` | Method → Table / Column | Sootまたは静的解析: INSERT/UPDATE/DELETE等のDB書き込み |
| `CONTAINS` | Table → Column | DDL解析: テーブルがカラムを持つ |
| `IMPLEMENTS` | Document → Method / Class | ドキュメントと実装の紐付け |
| `MAPS_TO` | Variable / Column → DomainConcept | 同義語・表記ゆれの吸収 |

## インデックス・制約

- 各ノードラベルに一意性制約 (`id` プロパティ)
- ベクトルインデックス: `Method`, `Class`, `Variable`, `Column`, `Document` の `embedding` プロパティ
