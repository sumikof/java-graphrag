# レポートテンプレート設定

`config/report-template.yml` がレポートの章立てを決定する。

## YAML の構造

- `template_version`: 互換性管理用の整数 (現状 1)
- `levels.<L1|L2|L3|L4>.file`: 出力ファイル名テンプレート。プレースホルダは
  `{domain_slug}`, `{feature_slug}`, `{entrypoint_slug}`。
- `levels.<...>.sections`: `code` と `title` のペア配列。配列順がそのまま章順。
- `appendices`: 付録 (metrics / glossary / evidence-index 等)。

## 章の追加・除外

- 既存の `section-runners/<level>/<code>/SKILL.md` がある観点コードのみ有効。
- 観点を非表示にするには YAML の該当行をコメントアウトすれば良い。
- 新観点を追加するには (1) `analysis/aspects/<code>.py` を追加、
  (2) section-runner skill を追加、(3) YAML に行を追加。
