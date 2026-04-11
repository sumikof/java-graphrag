# REST API リファレンス

ベースURL: `http://localhost:8000/api/v1`

## エンドポイント一覧

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/health` | ヘルスチェック |
| POST | `/query` | 自然言語クエリ・影響調査 |
| GET/POST | `/graph/*` | グラフ直接操作 |
| POST | `/pipeline/*` | 取り込みパイプライン操作 |

---

## POST /api/v1/query

自然言語で影響調査クエリを実行し、LLMレポートを生成する。

### リクエスト

```json
{
  "question": "ユーザー認証処理に関係するメソッドはどれですか？",
  "options": {}
}
```

| フィールド | 型 | 必須 | 説明 |
|-----------|-----|------|------|
| `question` | string | ✓ | 自然言語での調査内容 |
| `options` | object | - | 追加オプション（拡張用） |

### レスポンス

```json
{
  "report": "認証処理に関係するメソッドとして以下が特定されました...",
  "seed_nodes": [
    {"id": "method::com.example.AuthService.login", "type": "Method", "score": 0.9521}
  ],
  "impacted_nodes": [
    {"id": "method::com.example.LoginController.doLogin", "type": "Method"}
  ],
  "related_documents": [
    {"title": "認証設計書", "doc_type": "design_doc", "content": "..."}
  ]
}
```

| フィールド | 型 | 説明 |
|-----------|-----|------|
| `report` | string | LLM生成のマークダウンレポート |
| `seed_nodes` | list[dict] | セマンティック検索ヒットノード |
| `impacted_nodes` | list[dict] | グラフ探索で発見された影響ノード |
| `related_documents` | list[dict] | 関連ドキュメント |

---

## GET /api/v1/health

```json
{"status": "ok"}
```

---

## サーバー起動

```bash
# 開発モード（ホットリロード）
PYTHONPATH=. .venv/bin/uvicorn api.main:app --reload --port 8000

# 本番モード
PYTHONPATH=. .venv/bin/uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 4
```

## Python クライアント例

```python
import httpx

response = httpx.post(
    "http://localhost:8000/api/v1/query",
    json={"question": "注文処理の影響範囲を教えてください"}
)
data = response.json()
print(data["report"])
for node in data["seed_nodes"]:
    print(f"  [{node['type']}] {node['id']} (score: {node['score']:.4f})")
```
