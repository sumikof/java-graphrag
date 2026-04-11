# Neo4j グラフスキーマ詳細

## 目次
1. [ノードラベルとプロパティ](#ノードラベルとプロパティ)
2. [エッジ（リレーションシップ）](#エッジリレーションシップ)
3. [インデックスと制約](#インデックスと制約)
4. [ノードID体系](#ノードid体系)

---

## ノードラベルとプロパティ

### Class
Javaクラス・インターフェース・抽象クラス・enumを表す。

| プロパティ | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UNIQUE) | `class::com.example.MyClass` |
| `name` | string (indexed) | クラス単純名 (`MyClass`) |
| `qualified_name` | string | 完全修飾名 (`com.example.MyClass`) |
| `type` | string | `"class"` / `"interface"` / `"abstract_class"` / `"enum"` |
| `file_path` | string | ソースファイルパス |
| `package` | string | パッケージ名 |
| `annotations` | list[string] | アノテーション一覧 (`["@Service", "@Transactional"]`) |
| `implements` | list[string] | 実装インターフェース一覧 |
| `extends` | string \| null | 継承クラス |
| `source_hash` | string \| null | ソースのMD5ハッシュ（変更検出用） |
| `embedding` | list[float] \| null | ベクター埋め込み（1536次元） |
| `updated_at` | datetime | 最終更新日時（ISO 8601） |

### Method
Javaメソッドを表す。

| プロパティ | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UNIQUE) | `method::com.example.MyClass.myMethod(String,int)` |
| `name` | string (indexed) | メソッド名 |
| `qualified_name` | string | `クラス完全修飾名.メソッド名` |
| `signature` | string | 完全シグネチャ（戻り値型含む） |
| `return_type` | string | 戻り値型 |
| `parameters` | list[string] | パラメータ型リスト |
| `annotations` | list[string] | アノテーション一覧 |
| `javadoc` | string \| null | Javadocコメント |
| `line_start` | int \| null | ソース開始行 |
| `line_end` | int \| null | ソース終了行 |
| `embedding` | list[float] \| null | ベクター埋め込み |
| `updated_at` | datetime | 最終更新日時 |

### Variable
フィールド・ローカル変数・パラメータを表す。

| プロパティ | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UNIQUE) | 変数識別子 |
| `name` | string | 変数名 |
| `type` | string | 変数の型 |
| `scope` | string | `"field"` / `"local"` / `"parameter"` |
| `embedding` | list[float] \| null | ベクター埋め込み |
| `updated_at` | datetime | 最終更新日時 |

### Table
DBテーブルを表す。

| プロパティ | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UNIQUE) | `table::SCHEMA.TABLE_NAME` |
| `physical_name` | string (indexed) | 物理テーブル名 |
| `logical_name` | string \| null | 論理テーブル名 |
| `schema_name` | string \| null | スキーマ名 |
| `comment` | string \| null | テーブルコメント |
| `updated_at` | datetime | 最終更新日時 |

### Column
DBカラムを表す。

| プロパティ | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UNIQUE) | `column::SCHEMA.TABLE.COLUMN` |
| `physical_name` | string | 物理カラム名 |
| `logical_name` | string \| null | 論理カラム名 |
| `data_type` | string | データ型（`VARCHAR(100)`, `INTEGER` 等） |
| `nullable` | bool | NULL許可フラグ |
| `comment` | string \| null | カラムコメント |
| `embedding` | list[float] \| null | ベクター埋め込み |
| `updated_at` | datetime | 最終更新日時 |

### Document
設計書・Jira・Wiki等をチャンク単位で保持する。

| プロパティ | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UNIQUE) | `doc::{source_id}::chunk_{index}` |
| `source_id` | string | 元ドキュメントID |
| `title` | string | ドキュメントタイトル |
| `content` | string | チャンクテキスト |
| `doc_type` | string | `"jira_ticket"` / `"design_doc"` / `"wiki"` / `"requirements"` |
| `url` | string \| null | 元ドキュメントURL |
| `chunk_index` | int | チャンク番号（0始まり） |
| `embedding` | list[float] \| null | ベクター埋め込み |
| `updated_at` | datetime | 最終更新日時 |

### DomainConcept
ドメイン概念・用語辞書エントリを表す。

| プロパティ | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UNIQUE) | 概念識別子 |
| `name` | string | 概念名 |
| `aliases` | list[string] | 別名・略称リスト |
| `description` | string \| null | 概念説明 |
| `updated_at` | datetime | 最終更新日時 |

---

## エッジ（リレーションシップ）

| エッジ型 | 起点 | 終点 | 意味 |
|----------|------|------|------|
| `CALLS` | Method | Method | メソッドがメソッドを呼び出す |
| `DECLARES` | Class | Method / Variable | クラスがメソッド・変数を宣言 |
| `READS` | Method | Table / Column | メソッドがテーブル・カラムを参照 |
| `WRITES` | Method | Table / Column | メソッドがテーブル・カラムへ書き込む |
| `IMPLEMENTS` | Class | Class | クラスがインターフェースを実装・クラスを継承 |
| `IMPLEMENTS` | Document | Method / Class | 設計書がコードに実装されている |
| `DESCRIBES` | Document | Method / Class / Table | 設計書がノードを説明 |
| `MAPS_TO` | Class | Table | JavaクラスとDBテーブルのマッピング |

エッジには任意の `properties` (dict) を付与可能。

---

## インデックスと制約

### ユニーク制約（全ラベル）
すべてのノードラベルで `id` プロパティにユニーク制約あり。

### B-treeインデックス
- `Class.name`
- `Method.name`
- `Table.physical_name`

### ベクターインデックス（コサイン類似度, 1536次元）
| インデックス名 | 対象プロパティ |
|----------------|----------------|
| `vector_method_embedding` | Method.embedding |
| `vector_document_embedding` | Document.embedding |
| `vector_column_embedding` | Column.embedding |
| `vector_variable_embedding` | Variable.embedding |
| `vector_class_embedding` | Class.embedding |

---

## ノードID体系

| ラベル | IDフォーマット | 例 |
|--------|---------------|-----|
| Class | `class::{完全修飾名}` | `class::com.example.service.OrderService` |
| Method | `method::{完全修飾名}.{メソッド名}({引数型,...})` | `method::com.example.service.OrderService.create(Order)` |
| Variable | `variable::{スコープ}::{名前}` | `variable::field::orderId` |
| Table | `table::{スキーマ}.{テーブル名}` | `table::SHOP.ORDER_MST` |
| Column | `column::{スキーマ}.{テーブル}.{カラム}` | `column::SHOP.ORDER_MST.ORDER_ID` |
| Document | `doc::{source_id}::chunk_{n}` | `doc::jira-1234::chunk_0` |
| DomainConcept | `concept::{名前}` | `concept::注文処理` |
