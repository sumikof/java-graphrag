"""LLM-based impact analysis reporter."""

import logging
from openai import OpenAI

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """あなたはエンタープライズJavaシステムの専門アーキテクトです。
以下のコードグラフ情報を元に、開発者の質問に正確に答えてください。"""

USER_PROMPT_TEMPLATE = """## 関連メソッド
{methods}

## 呼び出し関係
{call_graph}

## 関連ドキュメント
{documents}

## 関連テーブル
{tables}

## 質問
{question}

## 指示
- 影響範囲を具体的なクラス名・メソッド名で示してください
- 修正が必要なコード箇所を優先度付きでリストアップしてください
- 不明な点は「グラフ情報に含まれていないため不明」と明示してください"""


class LLMReporter:
    def __init__(self, api_key: str, base_url: str, model: str = "gpt-4o"):
        self._client = OpenAI(api_key=api_key, base_url=base_url)
        self._model = model

    def generate_report(
        self,
        question: str,
        seed_nodes: list[dict],
        impacted_nodes: list[dict],
        documents: list[dict],
        tables: list[dict],
    ) -> str:
        """Generate impact analysis report using LLM."""
        methods_text = self._format_nodes(seed_nodes + impacted_nodes)
        call_graph_text = self._format_call_graph(seed_nodes, impacted_nodes)
        docs_text = self._format_documents(documents)
        tables_text = self._format_tables(tables)

        prompt = USER_PROMPT_TEMPLATE.format(
            methods=methods_text,
            call_graph=call_graph_text,
            documents=docs_text,
            tables=tables_text,
            question=question,
        )

        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        )
        content = response.choices[0].message.content
        return content or ""

    def _format_nodes(self, nodes: list[dict]) -> str:
        if not nodes:
            return "(なし)"
        lines = []
        for node in nodes:
            name = node.get("name") or node.get("id", "unknown")
            node_type = node.get("type", "")
            lines.append(f"- {name} [{node_type}]" if node_type else f"- {name}")
        return "\n".join(lines)

    def _format_call_graph(self, seeds: list[dict], impacted: list[dict]) -> str:
        if not seeds and not impacted:
            return "(なし)"
        seed_names = [n.get("name") or n.get("id", "?") for n in seeds]
        impacted_names = [n.get("name") or n.get("id", "?") for n in impacted]
        lines = []
        if seed_names:
            lines.append(f"起点: {', '.join(seed_names)}")
        if impacted_names:
            lines.append(f"影響先: {', '.join(impacted_names)}")
        return "\n".join(lines)

    def _format_documents(self, docs: list[dict]) -> str:
        if not docs:
            return "(なし)"
        lines = []
        for doc in docs:
            title = doc.get("title") or doc.get("id", "unknown")
            lines.append(f"- {title}")
        return "\n".join(lines)

    def _format_tables(self, tables: list[dict]) -> str:
        if not tables:
            return "(なし)"
        lines = []
        for table in tables:
            name = table.get("name") or table.get("id", "unknown")
            lines.append(f"- {name}")
        return "\n".join(lines)
