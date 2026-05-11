# SQLite スキーマ リファレンス

`analysis/schema.sql` の DDL を丸ごと掲載し、各テーブルの役割を補足する。

## DDL

```sql
CREATE TABLE analysis_run (
  id              TEXT PRIMARY KEY,
  project_root    TEXT NOT NULL,
  scope_json      TEXT NOT NULL,
  status          TEXT NOT NULL,
  model           TEXT,
  settings_json   TEXT,
  started_at      TEXT NOT NULL,
  finished_at     TEXT
);

CREATE TABLE domain (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL REFERENCES analysis_run(id),
  name            TEXT NOT NULL,
  package_prefix  TEXT NOT NULL,
  UNIQUE(run_id, name)
);

CREATE TABLE feature (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  domain_id       TEXT NOT NULL REFERENCES domain(id),
  name            TEXT NOT NULL,
  class_signatures TEXT NOT NULL
);

CREATE TABLE entrypoint (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  domain_id       TEXT REFERENCES domain(id),
  feature_id      TEXT REFERENCES feature(id),
  kind            TEXT NOT NULL,
  signature       TEXT NOT NULL,
  neo4j_node_id   TEXT NOT NULL
);

CREATE TABLE section (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  level           TEXT NOT NULL,
  target_kind     TEXT NOT NULL,
  target_id       TEXT NOT NULL,
  section_code    TEXT NOT NULL,
  status          TEXT NOT NULL,
  content_md      TEXT,
  summary_md      TEXT,
  model           TEXT,
  tokens_in       INTEGER,
  tokens_out      INTEGER,
  error           TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  UNIQUE(run_id, level, target_kind, target_id, section_code)
);

CREATE INDEX idx_section_run_status ON section(run_id, status);
CREATE INDEX idx_section_target ON section(run_id, target_kind, target_id);

CREATE TABLE evidence (
  id              TEXT PRIMARY KEY,
  section_id      TEXT NOT NULL REFERENCES section(id),
  source_type     TEXT NOT NULL,
  ref             TEXT NOT NULL,
  line_range      TEXT,
  excerpt         TEXT
);
CREATE INDEX idx_evidence_section ON evidence(section_id);

CREATE TABLE source_cache (
  file_path       TEXT PRIMARY KEY,
  sha256          TEXT NOT NULL,
  summary_md      TEXT,
  last_read_at    TEXT NOT NULL
);

CREATE TABLE llm_call (
  id              TEXT PRIMARY KEY,
  section_id      TEXT REFERENCES section(id),
  prompt_hash     TEXT,
  prompt_excerpt  TEXT,
  response_excerpt TEXT,
  tokens_in       INTEGER,
  tokens_out      INTEGER,
  cost            REAL,
  ts              TEXT NOT NULL
);

CREATE TABLE report (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  level           TEXT NOT NULL,
  target_kind     TEXT NOT NULL,
  target_id       TEXT NOT NULL,
  path            TEXT NOT NULL,
  generated_at    TEXT NOT NULL
);
```

## テーブル説明

**analysis_run** — 1 行 = 1 回の解析セッション。`scope_json` で対象ドメイン・機能の絞り込み条件を保持する。`status` は `running` / `done` / `failed` のいずれか。

**domain** — プリスキャン時に Neo4j グラフから自動検出されるドメイン（パッケージプレフィックス単位）。同一 run_id で名前が重複しないよう UNIQUE 制約を持つ。

**feature** — ドメイン内のクラスグループ（機能単位）。`class_signatures` にはそのフィーチャーに属するクラス署名の JSON 配列を格納する。

**entrypoint** — Soot によって導出された開始メソッド（エントリーポイント）。`kind` は HTTP endpoint / batch / event handler などの分類。`neo4j_node_id` で Neo4j の Method ノードと紐付ける。

**section** — 1 行 = 1 観点 = 1 LLM コール分の解析結果。`section_code`（例: `L4-04-call-sequence`）と `target_id` の組み合わせで観点を特定する。`content_md` に本文、`summary_md` に上位集約用の圧縮表現を格納する。`status` は `pending` / `running` / `done` / `failed` / `blocked` / `invalidated` のいずれか。

**evidence** — 各 section が参照した根拠の引用記録。`source_type` は `neo4j` / `file` / `doc_chunk` のいずれか。監査・再現性確保のため必ず残す。

**source_cache** — ファイルの sha256 ハッシュと最終読み取り日時のキャッシュ。依存ファイルが変更された際に section を `invalidated` へ遷移させる判断に使う。

**llm_call** — LLM 呼び出しの監査ログ。`prompt_hash` でプロンプトの同一性を追跡し、コスト・トークン数を記録する。`section_id` が NULL の場合はシステムレベルの呼び出し（prescan 等）を示す。

**report** — 生成済み Markdown レポートのインデックス。`path` はリポジトリルートからの相対パス。レポートを再生成した場合は上書きされる。
