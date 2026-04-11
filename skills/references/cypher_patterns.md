# よく使うCypherクエリパターン集

## 目次
1. [ノード検索](#ノード検索)
2. [呼び出し関係の探索](#呼び出し関係の探索)
3. [テーブルアクセス解析](#テーブルアクセス解析)
4. [ドキュメント連携](#ドキュメント連携)
5. [セマンティック検索（Cypher）](#セマンティック検索cypher)
6. [集計・統計](#集計統計)

---

## ノード検索

### クラスを名前で検索
```cypher
MATCH (c:Class)
WHERE c.name = 'OrderService'
RETURN c
```

### パッケージ配下の全クラスを取得
```cypher
MATCH (c:Class)
WHERE c.package STARTS WITH 'com.example.service'
RETURN c.name, c.type, c.file_path
ORDER BY c.name
```

### アノテーション付きクラスを検索
```cypher
MATCH (c:Class)
WHERE '@Controller' IN c.annotations OR '@RestController' IN c.annotations
RETURN c.name, c.annotations
```

### クラスのメソッド一覧を取得
```cypher
MATCH (c:Class {name: 'OrderService'})-[:DECLARES]->(m:Method)
RETURN m.name, m.signature, m.return_type
ORDER BY m.name
```

---

## 呼び出し関係の探索

### あるメソッドの呼び出し先（最大3段階）
```cypher
MATCH path = (start:Method {name: 'createOrder'})-[:CALLS*1..3]->(callee:Method)
RETURN nodes(path) AS nodes, relationships(path) AS rels
```

### あるメソッドの呼び出し元（最大3段階）
```cypher
MATCH path = (caller:Method)-[:CALLS*1..3]->(target:Method {name: 'createOrder'})
RETURN nodes(path) AS nodes, relationships(path) AS rels
```

### 特定クラスの全メソッドへの呼び出し元クラスを取得
```cypher
MATCH (caller:Method)-[:CALLS]->(m:Method)<-[:DECLARES]-(c:Class {name: 'OrderService'})
MATCH (caller)<-[:DECLARES]-(callerClass:Class)
RETURN DISTINCT callerClass.name AS caller_class, caller.name AS caller_method, m.name AS called_method
ORDER BY caller_class, caller_method
```

### 循環参照（相互呼び出し）を検出
```cypher
MATCH (a:Method)-[:CALLS]->(b:Method)-[:CALLS]->(a)
RETURN a.qualified_name, b.qualified_name
```

---

## テーブルアクセス解析

### 特定テーブルにアクセスするメソッドを取得
```cypher
MATCH (m:Method)-[:READS|WRITES]->(t:Table)
WHERE t.physical_name = 'ORDER_MST'
RETURN m.qualified_name, 
       CASE WHEN (m)-[:READS]->(t) THEN 'READ' ELSE '' END AS reads,
       CASE WHEN (m)-[:WRITES]->(t) THEN 'WRITE' ELSE '' END AS writes
```

### テーブルとそのカラム一覧
```cypher
MATCH (t:Table {physical_name: 'ORDER_MST'})<-[:DECLARES]-(c:Column)
RETURN t.physical_name, c.physical_name, c.data_type, c.nullable, c.comment
ORDER BY c.physical_name
```

### メソッドからアクセスするテーブル・カラム一覧
```cypher
MATCH (m:Method)-[r:READS|WRITES]->(target)
WHERE m.qualified_name CONTAINS 'OrderService'
RETURN m.name, type(r) AS access_type, 
       labels(target)[0] AS target_type,
       COALESCE(target.physical_name, target.id) AS target_name
ORDER BY m.name, access_type
```

### テーブルへの書き込みメソッドを呼び出す上位メソッドを取得
```cypher
MATCH (writer:Method)-[:WRITES]->(t:Table {physical_name: 'ORDER_MST'})
MATCH (caller:Method)-[:CALLS*1..3]->(writer)
RETURN DISTINCT caller.qualified_name AS entry_point, writer.name AS writer
ORDER BY entry_point
```

---

## ドキュメント連携

### あるメソッドに関連するドキュメントを取得
```cypher
MATCH (d:Document)-[:IMPLEMENTS|DESCRIBES]->(n)
WHERE n.id = 'method::com.example.service.OrderService.createOrder(Order)'
RETURN d.title, d.doc_type, d.content, d.url
```

### キーワードを含むドキュメントチャンクを取得
```cypher
MATCH (d:Document)
WHERE d.content CONTAINS '注文処理' AND d.doc_type = 'requirements'
RETURN d.title, d.chunk_index, d.content
ORDER BY d.title, d.chunk_index
LIMIT 10
```

### ドキュメントからコード実装へ辿る
```cypher
MATCH (d:Document {doc_type: 'design_doc'})-[:IMPLEMENTS]->(m:Method)
RETURN d.title, collect(m.qualified_name) AS implementations
ORDER BY d.title
```

---

## セマンティック検索（Cypher）

### ベクター近傍検索（Methodノード）
```cypher
CALL db.index.vector.queryNodes('vector_method_embedding', 10, $embedding)
YIELD node, score
RETURN node.id, node.name, score
ORDER BY score DESC
```

### ベクター近傍検索（複数種別 UNION）
```cypher
CALL db.index.vector.queryNodes('vector_method_embedding', 5, $embedding)
YIELD node, score
RETURN node.id, labels(node)[0] AS type, score
UNION
CALL db.index.vector.queryNodes('vector_document_embedding', 5, $embedding)
YIELD node, score
RETURN node.id, labels(node)[0] AS type, score
ORDER BY score DESC
```

### セマンティック検索結果からグラフ展開
```cypher
// セマンティック検索で取得したノードIDから呼び出し関係を展開
WITH $seed_ids AS ids
MATCH path = (start)-[:CALLS*1..2]->(end)
WHERE start.id IN ids
RETURN nodes(path), relationships(path)
```

---

## 集計・統計

### ノード種別の件数
```cypher
MATCH (n)
RETURN labels(n)[0] AS label, count(n) AS count
ORDER BY count DESC
```

### 最もCALLSエッジが多いメソッド（ホットスポット）
```cypher
MATCH (m:Method)<-[:CALLS]-(callers)
RETURN m.qualified_name, count(callers) AS call_count
ORDER BY call_count DESC
LIMIT 20
```

### テーブルアクセス頻度ランキング
```cypher
MATCH (m:Method)-[:READS|WRITES]->(t:Table)
RETURN t.physical_name, count(m) AS access_count
ORDER BY access_count DESC
LIMIT 10
```

### Embeddingが未設定のノードを確認
```cypher
MATCH (n)
WHERE n.embedding IS NULL AND labels(n)[0] IN ['Method', 'Document', 'Column', 'Variable', 'Class']
RETURN labels(n)[0] AS label, count(n) AS missing_count
```
