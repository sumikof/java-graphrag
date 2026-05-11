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
