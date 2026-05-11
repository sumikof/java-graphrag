---
name: system-analysis
description: >
  Java GraphRAG プロジェクトの階層的システム解析（L1〜L4）を実行するオーケストレータ。
  リアーキト判断用の Markdown レポートを生成するために、SQLite に蓄積する観点単位の
  Map-Reduce 解析を駆動する。
  使用場面: (1) `graphrag.py analyze init` で run を初期化、(2) 観点ごとに sub-skill を
  呼び出して section を埋める、(3) `analyze report` でレポート組立、を1セッションで通す。
---

# System Analysis オーケストレータ

## 役割

1. `graphrag.py analyze init` を起動して `run_id` を取得する。
2. `graphrag.py analyze run <run_id>` で次に処理すべき観点のコンテキストJSONを取得する。
3. コンテキストJSONの `section_code` に対応する section-runner skill を `Skill` ツールで呼ぶ。
4. 全観点が `done` になるまで 2〜3 を繰り返す。
5. `graphrag.py analyze report <run_id>` を呼んでレポートを組み立てる。

## 手順

### Step 1. run 初期化

Bash:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze init [--scope-domain X Y]
```

標準出力に出る `run_id` を保持する。

### Step 2. 進捗確認

Bash:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze status <run_id>
```

`pending` または `failed` が 0 でない限り次に進む。

### Step 3. 次の観点コンテキストを取得

Bash:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze run <run_id>
```

標準出力は JSON で以下のキーを持つ:
- `section.section_code` — 次に処理すべき観点コード
- `section.id`, `section.target_kind`, `section.target_id`, `section.level`
- `context` — 観点ごとに必要な情報の dict

### Step 4. sub-skill 呼び出し

`section.section_code` に応じて以下のスキルを Skill ツールで呼び出す:

- `L4-04-call-sequence` → `system-analysis/section-runners/L4/L4-04-call-sequence`
- `L3-2-feature-classes` → `system-analysis/section-runners/L3/L3-2-feature-classes`
- `L2-3-domain-entrypoints` → `system-analysis/section-runners/L2/L2-3-domain-entrypoints`
- `L1-D-metrics` → `system-analysis/section-runners/L1/L1-D-metrics`

スキルへの入力として、Step 3 の JSON 全文をそのまま渡す。

### Step 5. 結果記録

sub-skill が `content_md`/`summary_md`/`evidences` を返したら以下を実行:

1. ペイロードを一時ファイルに書き出す:
```
PAYLOAD=$(mktemp)
cat > $PAYLOAD <<'EOF'
{
  "section_id": "<sec.id>",
  "content_md": "...",
  "summary_md": "...",
  "evidences": [{"source_type": "neo4j", "ref": "...", "excerpt": "..."}, ...]
}
EOF
```

2. record コマンドを呼ぶ:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze record <run_id> --payload $PAYLOAD
```

失敗時は次の観点に進む（最大 3 回までリトライ。3 回連続失敗時は手動介入を促す）。

### Step 6. レポート組立

`status` の `pending` が 0 になったら:

```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze report <run_id>
```

`reports/<run_id>/README.md` のパスが出力される。ユーザに結果を提示する。

## リトライ・再開

- セッション中断後の再開は Step 2 から再開すれば良い。`done` の観点は SQLite に保存済みなのでスキップされる。
- 観点を強制再実行する場合は SQLite で該当 section の status を `pending` に戻す（または将来追加される `--force` オプションを使う）。

## 参照

- references/prompt-output-schema.md
- references/evidence-conventions.md
- references/section-catalog.md
- references/sqlite-schema.md
- references/report-template.md
