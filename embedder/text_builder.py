"""Build text used as Embedding input for each node label.

Functions accept the node's property dict (as returned by
``properties(n)`` in Cypher) so they can be reused by the embed
pipeline which reads nodes back from Neo4j.
"""

from typing import Callable


def class_text(props: dict) -> str:
    parts = [props.get("name") or "", props.get("package") or ""]
    annotations = props.get("annotations") or []
    if annotations:
        parts.append(" ".join(annotations))
    javadoc = props.get("javadoc")
    if javadoc:
        parts.append(javadoc)
    return " ".join(p for p in parts if p)


def method_text(props: dict) -> str:
    parts = [props.get("name") or "", props.get("signature") or ""]
    javadoc = props.get("javadoc")
    if javadoc:
        parts.append(javadoc)
    return " ".join(p for p in parts if p)


def variable_text(props: dict) -> str:
    return f"{props.get('name') or ''} {props.get('type') or ''}".strip()


def table_text(props: dict) -> str:
    parts = [props.get("physical_name") or ""]
    if props.get("logical_name"):
        parts.append(props["logical_name"])
    if props.get("comment"):
        parts.append(props["comment"])
    return " ".join(p for p in parts if p)


def column_text(props: dict) -> str:
    parts = [props.get("physical_name") or ""]
    if props.get("logical_name"):
        parts.append(props["logical_name"])
    if props.get("comment"):
        parts.append(props["comment"])
    return " ".join(p for p in parts if p)


def document_text(props: dict) -> str:
    title = props.get("title") or ""
    content = props.get("content") or ""
    return f"{title} {content}".strip()


TEXT_BUILDERS: dict[str, Callable[[dict], str]] = {
    "Class": class_text,
    "Method": method_text,
    "Variable": variable_text,
    "Table": table_text,
    "Column": column_text,
    "Document": document_text,
}
