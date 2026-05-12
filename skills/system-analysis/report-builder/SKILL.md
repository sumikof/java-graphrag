---
name: system-analysis/report-builder
description: 完成したセクションを集約して Markdown レポートを `reports/<run_id>/` に出力する。
---

# Report Builder

## 手順

1. `graphrag.py analyze status <run_id>` で pending が 0 であることを確認。
   - 0 でない場合は完了していない観点があるためレポート生成を中断し、オーケストレータに戻す。
2. `graphrag.py analyze report <run_id>` を実行。
3. 出力先パス (`reports/<run_id>/README.md`) を呼び出し元に返す。
4. ユーザに完了報告: 「レポートを `reports/<run_id>/README.md` に生成しました」。

## テンプレートのカスタマイズ

`config/report-template.yml` を編集すれば章順や観点採用を変えられる。
`--template <path>` で別ファイルを指定して試すことも可能。
