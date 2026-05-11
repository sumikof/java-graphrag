# システム解析スキル群 設計書

- **作成日**: 2026-05-11
- **目的**: 既存 Java GraphRAG プロジェクトに対し、リアーキテクトの判断材料となる詳細解析レポートを生成するための **スキル群** と **解析基盤（SQLite + Python パッケージ）** を設計する。
- **位置づけ**: 既存スキル `java-graphrag-db` を解析時に内部利用し、Neo4j に蓄積済みの構造／意味情報と、リポジトリ内の実ドキュメントを組み合わせて、階層的なシステム解析レポートを段階的に構築する。

---

## 1. 背景と動機

現状、`java-graphrag-db` スキルはユーザの自然言語クエリに対して影響範囲・関連箇所を返す **問い合わせ応答型** の利用に最適化されている。一方で、システム全体のリアーキテクト（ドメイン分割／マイクロサービス化）には、システム全体・ドメイン・機能・エントリーポイントの各階層を網羅した詳細レポートが必要であり、単一の LLM プロンプトでは表現容量・精度の双方で不足する。

本設計では、解析を以下の二軸で分割する。

1. **階層方向**:L1 システム全体 / L2 ドメイン / L3 機能 / L4 エントリーポイント（詳細設計書）
2. **観点方向**:各階層をさらに観点（セクション）に分解し、**1 観点 ＝ 1 LLM コール ＝ SQLite 上の 1 レコード** を最小単位とする

これにより精度を担保しつつ、観点ごとにスキル化して個別に評価・改善できる開発体験を実現する。

---

## 2. ゴールと非ゴール

### ゴール
- リアーキト判断の根拠となる **階層的解析レポート** を Markdown で生成できる。
- 各観点（セクション）が独立した小スキルとして実装され、**個別に確認・改善** できる。
- 1 度の解析が中断しても **観点単位で再開** できる。
- 解析の途中断面が常に **SQLite に保存** され、生成内容と根拠（Neo4j ノード ID / ファイルパス / 行範囲 / ドキュメント参照）が後追い可能。
- レポートの章立て・観点採用可否を **設定ファイル** で変更でき、コード変更なしに構成を更新できる。

### 非ゴール
- 実行時挙動の動的解析（プロファイリング、トレース）は対象外。Soot による静的呼出グラフのみ利用する。
- 自動リアーキト案の生成（マイクロサービス境界の自動提案）は範囲外。本設計の出力を**人間が判断する**ための土台とする。
- 多言語対応。対象は Java プロジェクトのみ。

---

## 3. 全体アーキテクチャ

```
              ┌────────────────────────────────────────┐
              │     skills/system-analysis/SKILL.md    │  オーケストレータ
              │     （計画作成・進行制御・再開）         │
              └───────────────┬────────────────────────┘
                              │ Skill ツールで呼び出し
        ┌─────────────────────┼─────────────────────────┐
        ▼                     ▼                         ▼
 ┌──────────────┐    ┌────────────────────┐   ┌───────────────────┐
 │ prescan      │    │ section-runners/   │   │ report-builder    │
 │ (L0)         │    │ L1-A 〜 L4-10 個別 │   │ (テンプレ駆動)    │
 └──────┬───────┘    └────────┬───────────┘   └─────────┬─────────┘
        │                     │                         │
        ▼                     ▼                         ▼
                  ┌───────────────────────────┐
                  │  analysis/ パッケージ     │  Python ユーティリティ
                  │  - sqlite ストア          │
                  │  - neo4j クライアント     │
                  │  - file/doc リーダー      │
                  │  - 計画立案 / status      │
                  └─────────┬─────────────────┘
                            ▼
                  ┌──────────────────────────┐
                  │  .graphrag/analysis/     │
                  │   <run_id>.db (SQLite)   │
                  └──────────────────────────┘
```

- Claude（オーケストレータ）はスキル `SKILL.md` の手順に従い、計画 → 観点ごとの sub-skill 呼び出し → 集約 → レポート組立、というループを回す。
- LLM 呼び出しは Claude セッション内のテキスト生成として行われ、観点ごとに完結する短いプロンプトで実施する。
- 共通の I/O（SQLite、Neo4j、ファイル）は Python 側 `analysis/` パッケージにまとめ、各スキルから呼び出す。

---

## 4. 解析プロセス

### 4.1 全体フロー（ボトムアップ詳細化）

```
[L0 プリスキャン]    軽量・決定的・LLM 最小
  - Neo4j 集計（パッケージ/クラス/メソッド/エントリーポイント/テーブル/ドキュメント数）
  - Soot エントリーポイントを entrypoint テーブルへ登録
  - パッケージ階層から domain 自動分類 → domain テーブル
  - クラス群を feature にグルーピング → feature テーブル
  - L1 観点 1-A 〜 1-G の「速報スケッチ」を section に1パスで暫定書き込み
    （後段の詳細解析を経て上書きされる、全体観把握のための前駆）
       ↓
[L4 詳細]   エントリーポイント単位で観点1〜10をLLMで埋める
       ↓
[L3 詳細]   L4 セクションの summary を参照して機能単位の観点を埋める
       ↓
[L2 詳細]   L3 セクションの summary を参照してドメイン単位の観点を埋める
       ↓
[L1 詳細]   L0 スケッチ＋下位層集約で 1-A 〜 7 を完成版に書き直す
       ↓
[組立]      section をテンプレート定義に従ってレポート Markdown へ流し込む
```

### 4.2 解析順序の理由

- 「全体プリスキャン → 詳細はボトムアップ」を採用。プリスキャンによって解析計画（対象観点件数、進捗目盛、レポート目次）が確定し、後続の見積もりが取れる。
- 詳細はボトムアップで進める。L4 で確定した「処理シーケンス・DB アクセス・外部連携」の事実を、L3 → L2 → L1 へ要約付きで集約することで、上位層プロンプトに渡す情報を圧縮しつつ精度を維持する。

### 4.3 ステップとプロンプト戦略

- 各観点プロンプトの入力は固定スキーマ:
  - `target_id`, `target_kind`（system / domain / feature / entrypoint）
  - `section_code`（例: `L4-04-call-sequence`）
  - 引用可能な Neo4j ノード（種別ごとに上限件数）
  - 引用可能なファイル断片（パス + 行範囲 + テキスト）
  - 下位層 `section.summary_md`（上位層解析時のみ）
- 各観点プロンプトの出力は **Markdown 章テンプレート** 固定。各観点は同じ書式（小見出し、根拠表、引用リスト）を出す。
- LLM 出力は `section.content_md`、それと同時に短縮版 `section.summary_md`（200〜400字程度）も同一プロンプトで要求し、上位層集約のコスト削減に使う。

### 4.4 ドキュメント参照ポリシー

- 既定では Neo4j 内の `Document` ノード（チャンク化済み）を意味検索で引く。
- チャンクが断片的で文脈不足な場合、`evidence.source_type='file'` として **リポジトリ内の実ドキュメントファイル**（`docs/`, `specs/` 等）を直接読みに行く。
- 引用は常に `evidence` テーブルに記録し、引用元と引用範囲が事後に検証可能であることを保証する。

---

## 5. スキル構成と責務

観点（セクション）と 1:1 でスキルを切り出し、オーケストレータが計画に基づき順次呼び出す。レベル横断のユーティリティ（プリスキャン・レポート組立）も独立スキルとする。

### 5.1 ディレクトリ構成

```
skills/system-analysis/
  SKILL.md                                    ← オーケストレータ（計画/進行/再開）
  references/
    sqlite-schema.md                          ← SQLite テーブル詳細
    report-template.md                        ← 既定テンプレートのフォーマット
    prompt-output-schema.md                   ← 観点プロンプトの共通出力スキーマ
    evidence-conventions.md                   ← 引用記録ルール
    section-catalog.md                        ← 全観点コードの一覧と説明
  prescan/SKILL.md                            ← L0 プリスキャン
  section-runners/
    L1/
      L1-A-system-purpose/SKILL.md
      L1-B-stakeholders/SKILL.md
      L1-C-business-domain/SKILL.md
      L1-D-metrics/SKILL.md
      L1-E-system-boundaries/SKILL.md
      L1-F-operational-model/SKILL.md
      L1-G-history/SKILL.md
      L1-2-tech-stack/SKILL.md
      L1-3-domain-map/SKILL.md
      L1-4-entrypoint-summary/SKILL.md
      L1-5-cross-cutting/SKILL.md
      L1-6-data-model-overview/SKILL.md
      L1-7-risks/SKILL.md
    L2/
      L2-1-domain-responsibility/SKILL.md
      L2-2-domain-composition/SKILL.md
      L2-3-domain-entrypoints/SKILL.md
      L2-4-domain-tables/SKILL.md
      L2-5-domain-documents/SKILL.md
      L2-6-domain-dependencies/SKILL.md
      L2-7-domain-cohesion/SKILL.md
    L3/
      L3-1-feature-overview/SKILL.md
      L3-2-feature-classes/SKILL.md
      L3-3-feature-methods/SKILL.md
      L3-4-feature-data-access/SKILL.md
      L3-5-feature-documents/SKILL.md
      L3-6-feature-issues/SKILL.md
    L4/
      L4-01-signature-trigger/SKILL.md
      L4-02-inputs/SKILL.md
      L4-03-outputs/SKILL.md
      L4-04-call-sequence/SKILL.md
      L4-05-db-access/SKILL.md
      L4-06-transaction-exception/SKILL.md
      L4-07-external-integrations/SKILL.md
      L4-08-related-documents/SKILL.md
      L4-09-usecases/SKILL.md
      L4-10-rearch-notes/SKILL.md
  report-builder/SKILL.md                     ← テンプレ駆動の Markdown 組立
```

### 5.2 各スキルの責務

- **オーケストレータ `system-analysis/SKILL.md`**:解析 run の作成、計画立案、進行制御、resume、status 表示の手順を Claude に指示する。section の状態を SQLite で参照し、未完了の観点に対応する sub-skill を Skill ツール経由で呼ぶ。
- **prescan**:Neo4j 集計と Soot エントリーポイント取得、ドメイン／機能の自動分類、L1 速報スケッチの暫定生成。LLM 呼び出しは L1 暫定スケッチに限定し、それ以外は決定的処理。
- **section-runners/L*-*/SKILL.md**:単一観点の解析手順。共通入力（`run_id`, `target_id` 等）を受け、共通出力スキーマで section テーブルに書き込む。各スキルはそれぞれ独自のプロンプト・引用採取ロジック・検証手順を持つため、個別に改善・テスト可能。
- **report-builder**:`report-template.yml` を読み込み、section.content_md を章立てに従って組み上げ、`reports/<run_id>/...` に Markdown を生成。

### 5.3 共通ユーティリティ（Python 側）

`analysis/` パッケージ:
- `analysis/store.py`:SQLite スキーマ管理・CRUD（`Section`, `Evidence`, `Entrypoint`, `Domain`, `Feature`, `Run` の各 DAO）
- `analysis/planner.py`:解析計画立案（観点 × 対象の組合せ列挙、依存順制御）
- `analysis/neo4j_views.py`:オーケストレータと sub-skill から共通利用する Neo4j クエリ集（パッケージ集計、エントリーポイント、呼出鎖、テーブルアクセス、ドキュメント引き）
- `analysis/source_reader.py`:ファイル読込＋sha256＋抜粋切り出し（行範囲指定）
- `analysis/template.py`:`report-template.yml` 解釈とレポート組立
- `analysis/cli.py`:`graphrag.py analyze` サブコマンド一式

---

## 6. SQLite スキーマ

DB ファイル: `.graphrag/analysis/<run_id>.db`

```sql
CREATE TABLE analysis_run (
  id              TEXT PRIMARY KEY,           -- ULID or タイムスタンプ系
  project_root    TEXT NOT NULL,
  scope_json      TEXT NOT NULL,              -- フィルタ条件（domain/entrypoint絞り込み）
  status          TEXT NOT NULL,              -- pending|running|done|failed|aborted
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
  class_signatures TEXT NOT NULL              -- JSON array
);

CREATE TABLE entrypoint (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  domain_id       TEXT REFERENCES domain(id),
  feature_id      TEXT REFERENCES feature(id),
  kind            TEXT NOT NULL,              -- http_api|batch_job|scheduler|message_consumer|cli|main
  signature       TEXT NOT NULL,              -- 完全修飾シグネチャ
  neo4j_node_id   TEXT NOT NULL
);

CREATE TABLE section (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  level           TEXT NOT NULL,              -- L1|L2|L3|L4
  target_kind     TEXT NOT NULL,              -- system|domain|feature|entrypoint
  target_id       TEXT NOT NULL,              -- domain.id / feature.id / entrypoint.id / 'SYSTEM'
  section_code    TEXT NOT NULL,              -- e.g. L4-04-call-sequence
  status          TEXT NOT NULL,              -- pending|in_progress|done|failed|skipped|invalidated
  content_md      TEXT,                       -- 完成本文
  summary_md      TEXT,                       -- 200-400字短縮版（上位層へ渡す）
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
  source_type     TEXT NOT NULL,              -- neo4j|file|doc_chunk
  ref             TEXT NOT NULL,              -- neo4j_node_id | file_path | doc_chunk_id
  line_range      TEXT,                       -- "120-145" 等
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
  path            TEXT NOT NULL,              -- reports/<run_id>/... 相対
  generated_at    TEXT NOT NULL
);
```

### 中断再開ポリシー

- 状態遷移は `pending → in_progress → done | failed | skipped` を基本とし、`invalidated` は再解析判定で利用。
- resume 時: `status IN ('pending','failed','invalidated')` の section のみ再実行。`done` はスキップ。
- 再解析: 観点の依存対象（Neo4j ノードや引用ファイル）の sha256 / グラフ更新時刻が変化していたら `invalidated` に遷移。`--force` 指定時は対象観点を強制 invalidate。
- L3〜L1 の集約観点は、配下の section に未完了が残っている間は `blocked` として待機（planner が依存順を制御）。

---

## 7. レポート出力形式とテンプレート設定

### 7.1 出力先

```
reports/<run_id>/
  README.md                            ← 目次（L1〜L4 へのリンク、生成日時、対象スコープ）
  L1-system-overview.md
  L2-<domain-slug>/README.md
  L2-<domain-slug>/L3-<feature-slug>/README.md
  L2-<domain-slug>/L3-<feature-slug>/L4-<entrypoint-slug>.md
  appendix/
    metrics.md                          ← L0 集計値の一覧
    glossary.md                         ← 用語集（DomainConcept 由来）
    evidence-index.md                   ← 全 section の引用一覧（監査用）
```

### 7.2 テンプレート設定ファイル

`config/report-template.yml`（プロジェクト直下）でレポート構造を変更できる。コード変更なしに章立てを差し替え／観点採用可否を切り替え可能。

```yaml
template_version: 1
levels:
  L1:
    file: "L1-system-overview.md"
    sections:
      - code: L1-A-system-purpose
        title: "1-A. システム目的と業務上の役割"
      - code: L1-B-stakeholders
        title: "1-B. 主要ステークホルダー・利用者像"
      # ...省略
  L2:
    file: "L2-{domain_slug}/README.md"
    sections:
      - code: L2-1-domain-responsibility
        title: "ドメインの責務と業務概念"
      # ...
  L3:
    file: "L2-{domain_slug}/L3-{feature_slug}/README.md"
    sections:
      - code: L3-1-feature-overview
        title: "機能概要・責務"
      # ...
  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-01-signature-trigger
        title: "1. シグネチャ／URL／トリガ条件"
      # ...
appendices:
  - code: metrics
    file: "appendix/metrics.md"
  - code: glossary
    file: "appendix/glossary.md"
  - code: evidence-index
    file: "appendix/evidence-index.md"
```

- `report-builder` スキルはこの YAML を読み込み、`section_code` を解決して `content_md` を順に流し込む。
- 不要観点は YAML から外すだけで除外でき、新観点を増やす場合は section-runners 側に新スキルを追加し YAML に行を加える。

### 7.3 共通の観点章テンプレート

各 section.content_md の出力フォーマットを統一する（`references/prompt-output-schema.md` に定義）:

```markdown
## <観点タイトル>

### 要旨
<3-5行の結論サマリ>

### 詳細
<本文。事実→根拠の順。曖昧な箇所は「不明: 〜のため」と明記>

### 根拠
- [neo4j] node_id: ... — <抜粋>
- [file]  src/main/java/.../Foo.java:120-145 — <抜粋>
- [doc]   docs/spec/foo.md#section-2 — <抜粋>

### 不明点・未確定事項
- <観点で扱いきれなかったもの、追加調査の必要性>
```

---

## 8. 観点（セクション）カタログ

全観点コードと内容の一覧。各コードに対応する section-runner スキルが存在する。

### L1 システム全体
| code | タイトル |
|---|---|
| L1-A-system-purpose | システム目的と業務上の役割 |
| L1-B-stakeholders | 主要ステークホルダー・利用者像 |
| L1-C-business-domain | 対象業務領域・主要ユースケース |
| L1-D-metrics | システム規模メトリクス |
| L1-E-system-boundaries | システム境界・外部接続先 |
| L1-F-operational-model | 運用形態（オンライン/バッチ/常駐/SLA） |
| L1-G-history | システム変遷・歴史的経緯 |
| L1-2-tech-stack | 技術スタック・フレームワーク検出 |
| L1-3-domain-map | ドメイン一覧と相互依存 |
| L1-4-entrypoint-summary | エントリーポイント分類別サマリ |
| L1-5-cross-cutting | 共通基盤（認証/ロギング/Tx/例外） |
| L1-6-data-model-overview | 主要データモデル概観 |
| L1-7-risks | 横断的リスク・技術的負債の所見 |

### L2 ドメイン
| code | タイトル |
|---|---|
| L2-1-domain-responsibility | ドメインの責務と業務概念 |
| L2-2-domain-composition | 含まれるパッケージ・クラス・主要IF |
| L2-3-domain-entrypoints | 提供するエントリーポイント一覧 |
| L2-4-domain-tables | 利用テーブル（READ/WRITE 別） |
| L2-5-domain-documents | 関連ドキュメント（要件・設計書） |
| L2-6-domain-dependencies | 他ドメインへの依存（IN/OUT） |
| L2-7-domain-cohesion | 凝集度・結合度の所見 |

### L3 機能（クラス/モジュール群）
| code | タイトル |
|---|---|
| L3-1-feature-overview | 機能概要・責務 |
| L3-2-feature-classes | 構成クラスと役割 |
| L3-3-feature-methods | 公開メソッド・主要内部メソッド |
| L3-4-feature-data-access | データアクセス概要 |
| L3-5-feature-documents | 関連ドキュメント引用 |
| L3-6-feature-issues | 既知の課題・コードスメル |

### L4 エントリーポイント（詳細設計書）
| code | タイトル |
|---|---|
| L4-01-signature-trigger | シグネチャ／URL／トリガ条件 |
| L4-02-inputs | 入力（パラメータ／DTO／バリデーション） |
| L4-03-outputs | 出力（レスポンス／戻り値／副作用） |
| L4-04-call-sequence | 処理シーケンス（呼出グラフ整形） |
| L4-05-db-access | DB アクセス（テーブル × CRUD 行列） |
| L4-06-transaction-exception | トランザクション境界・例外フロー |
| L4-07-external-integrations | 外部連携（HTTP / MQ / ファイル等） |
| L4-08-related-documents | 関連ドキュメント・チケット紐付け |
| L4-09-usecases | 推定ユースケース |
| L4-10-rearch-notes | リアーキ観点での所見 |

---

## 9. CLI 設計

`graphrag.py analyze` サブコマンドを追加（既存 CLI を拡張）。

```bash
# 解析 run を初期化（プリスキャン実行＋計画作成）
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze init \
    --scope-domain order,payment   # 任意のフィルタ（省略時は全体）

# 計画に従って未完了観点を進める（中断可、再実行で resume）
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze run <run_id> \
    [--level L4]                    # レベル限定
    [--section L4-05-db-access]     # 観点限定
    [--target <entrypoint_id>]      # 対象限定

# 状態確認
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze status <run_id>

# レポート組立
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze report <run_id> \
    [--template config/report-template.yml]

# 強制再解析
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze run <run_id> \
    --section L4-04-call-sequence --target <entrypoint_id> --force
```

- `analyze init` で `analysis_run` 行と SQLite ファイルを作成し、L0 プリスキャンを実行する。
- `analyze run` は section の状態を見ながら適切な sub-skill を呼ぶフローを Claude に提示する形になるが、Python 側からも個別実行を可能にする。スキルから利用する場合は CLI を呼ぶのではなく `analysis.cli` の関数を直接 import する。

---

## 10. オーケストレータ手順（SKILL.md）

オーケストレータスキルは以下の手順を Claude に指示する。

1. **解析計画の確認**:`analysis_run` が無ければ `analyze init` を実行。あればその状態を読む。
2. **未完了観点リストの取得**:`section` テーブルから `status IN ('pending','failed','invalidated')` を取得し、依存順（L0 → L4 → L3 → L2 → L1 → 組立）に並べる。
3. **観点の実行**:先頭の観点 `section_code` に対応する section-runner スキルを Skill ツール経由で呼ぶ。section-runner が完了すると section.status が `done` になる。
4. **進捗報告**:N 件ごとに `analyze status` を表示し、ユーザに進捗を伝える。
5. **集約タイミング**:L4 が全部 `done` になった時点で L3 に進む。L3 完了で L2、L2 完了で L1 詳細に進む。
6. **レポート組立**:全 section が `done` になったら `analyze report` を呼ぶ。
7. **失敗時**:`failed` 観点は最大 N 回まで自動リトライ。それでも失敗する場合は `error` カラムを残して次に進む（成果物を部分的にでも出す）。
8. **中断**:ユーザが中断した場合、SQLite の状態がそのまま resume ポイント。次回 `analyze run <run_id>` で再開。

---

## 11. section-runner スキルの共通仕様

各 section-runner スキル（例: `L4-04-call-sequence/SKILL.md`）は以下を必ず備える。

- **入力契約**:`run_id`, `target_kind`, `target_id`, `section_code`（オーケストレータから渡される）。
- **手順**:
  1. `analysis.store` から対象（entrypoint/feature/domain）と既存 evidence を取得。
  2. Neo4j から観点に必要な情報を取得（共通クエリは `analysis.neo4j_views` を経由）。
  3. 必要に応じてファイル／ドキュメントを `analysis.source_reader` で取得。
  4. 観点専用プロンプトを構築し、LLM に送出（Claude セッション内テキスト生成）。
  5. 出力を `section` テーブルへ書き込み（`content_md` と `summary_md` 両方）。
  6. 引用を `evidence` テーブルへ書き込み。
  7. 失敗時は `status='failed'` と `error` を記録。
- **出力スキーマ**:`references/prompt-output-schema.md` に従う。
- **テスト**:スキル単位で「最小再現入力 → 期待される section 構造」を `tests/skills/` 配下にゴールデンテストとして配置。

これにより、各観点スキルを独立に改善・評価できる（プロンプトの差し替え、Neo4j クエリの最適化、引用採取の改善など）。

---

## 12. 実装方針（コード側）

### Python パッケージ構成

```
analysis/
  __init__.py
  store.py            ← SQLite DAO（Run/Domain/Feature/Entrypoint/Section/Evidence）
  schema.sql          ← 上記 §6 の DDL
  planner.py          ← 解析計画立案・依存順制御・進捗集計
  neo4j_views.py      ← 観点で再利用するクエリ集
  source_reader.py    ← ファイル読込・sha256・抜粋
  template.py         ← report-template.yml ロード・組立
  cli.py              ← graphrag.py analyze の実装
config/
  report-template.yml ← デフォルトテンプレート
tests/
  unit/test_analysis_store.py
  unit/test_planner.py
  unit/test_template.py
  integration/test_analyze_init.py
  skills/L4-04-call-sequence/  ← ゴールデンテスト
```

### 依存パッケージ

- 既存環境（CLAUDE.md 記載: `neo4j pydantic pydantic-settings openai langchain tree-sitter tree-sitter-java sqlglot fastapi uvicorn httpx pytest pytest-asyncio`）に加え、`sqlite3`（標準ライブラリ）と `PyYAML` を追加。
- 仮想環境（`.venv/`）の利用、`PYTHONPATH=. .venv/bin/python3` での実行を維持。

### 既存コードへの影響

- `query_engine/llm_reporter.py` の単発レポート機能はそのまま維持し、`analyze` コマンド群は別経路。
- `analyzers/soot_analyzer.py` のエントリーポイント列挙ロジックは `analysis.neo4j_views` から再利用される。

---

## 13. テスト戦略

- **ユニットテスト**:`analysis.store` の DAO、`planner` の依存順、`template` のレンダリング、`source_reader` のハッシュ・抜粋。
- **観点単位ゴールデンテスト**:section-runner スキルごとに、固定の Neo4j スナップショット＋ファイル断片に対し期待 Markdown を比較。LLM 出力の揺らぎは `summary_md` の構造的検証（章見出しの存在、根拠リストの非空、引用元 type の網羅）に絞る。
- **統合テスト**:`analyze init → run（限定スコープ）→ report` を小さな Java サンプルで一気通貫実行し、`reports/<run_id>/` の構成と整合性を検証。
- 既存テスト方針に従い `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v` で実行。

---

## 14. リアーキトとの接続

本解析の出力は次工程（リアーキ計画）で以下のように使われる想定:

- **ドメイン分割の根拠**:L2-7（凝集度・結合度）と L2-6（ドメイン間依存）からモジュール境界の候補を抽出。
- **API 化の判断材料**:L4-04（処理シーケンス）と L4-05（DB アクセス）から、サービス境界を跨ぐ呼出を可視化。
- **データ分離の判断材料**:L1-6 と L4-05 を突き合わせ、テーブル所有を再配分する案を立てやすくする。
- **移行リスク評価**:L1-7 と L4-10（リアーキ所見）の集約から、優先度付け。

---

## 15. オープン問題と将来拡張

- **複数 run の差分**:過去 run の section と現行 run の section を diff し、リアーキ過程での変化を追跡できると有用。次フェーズで `analyze diff <run_a> <run_b>` を検討。
- **インタラクティブ修正**:ユーザが特定 section の content_md を手で書き直して `status='done'` にロックする運用も想定される。`section.locked` フラグを将来追加可能なよう余地を残す。
- **複数言語**:現状 Java のみ。Kotlin / Groovy 等のサポートは Tree-sitter プロファイルを足せば拡張可能だが、本設計では非ゴール。
- **マルチプロジェクト**:複数モジュールにまたがる大規模リポジトリへの対応は、`scope_json` の拡張で吸収する想定。
