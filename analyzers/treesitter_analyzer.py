"""Tree-sitter based Java source code analyzer.

Parses Java source files and extracts ClassNode, MethodNode, and VariableNode
objects for loading into the Neo4j graph.
"""

import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from graph.models import ClassNode, MethodNode, VariableNode

logger = logging.getLogger(__name__)

JAVA_LANGUAGE = Language(tsjava.language())


@dataclass
class AnalysisResult:
    classes: list[ClassNode] = field(default_factory=list)
    methods: list[MethodNode] = field(default_factory=list)
    variables: list[VariableNode] = field(default_factory=list)
    file_path: str = ""
    source_hash: str = ""


class TreeSitterAnalyzer:
    """Analyzes Java source files using tree-sitter."""

    def __init__(self) -> None:
        self._parser = Parser(JAVA_LANGUAGE)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze_file(self, file_path: str | Path) -> AnalysisResult:
        """Parse a single Java file and return extracted nodes."""
        file_path = Path(file_path)
        source = file_path.read_bytes()
        source_hash = hashlib.sha256(source).hexdigest()
        tree = self._parser.parse(source)
        file_path_str = str(file_path)

        classes = self._extract_classes(tree, source, file_path_str, source_hash)
        methods = self._extract_methods(tree, source, classes)
        variables = self._extract_variables(tree, source, classes)

        return AnalysisResult(
            classes=classes,
            methods=methods,
            variables=variables,
            file_path=file_path_str,
            source_hash=source_hash,
        )

    def analyze_directory(self, directory: str | Path) -> list[AnalysisResult]:
        """Recursively find and analyze all *.java files in directory."""
        directory = Path(directory)
        results: list[AnalysisResult] = []
        for java_file in sorted(directory.rglob("*.java")):
            try:
                results.append(self.analyze_file(java_file))
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to analyze %s: %s", java_file, exc)
        return results

    # ------------------------------------------------------------------
    # Extraction helpers
    # ------------------------------------------------------------------

    def _extract_classes(
        self,
        tree,
        source: bytes,
        file_path: str,
        source_hash: str,
    ) -> list[ClassNode]:
        """Extract class/interface/enum declarations from AST."""
        package = self._extract_package(tree, source)
        class_node_types = {
            "class_declaration": "class",
            "interface_declaration": "interface",
            "enum_declaration": "enum",
        }
        nodes = self._find_nodes(tree.root_node, set(class_node_types.keys()))
        results: list[ClassNode] = []

        for node in nodes:
            name_node = node.child_by_field_name("name")
            if name_node is None:
                continue
            name = self._get_text(name_node, source)

            # Determine type; check if "abstract" is in modifiers
            raw_type = class_node_types.get(node.type, "class")
            if raw_type == "class" and self._has_abstract_modifier(node, source):
                raw_type = "abstract_class"

            annotations = self._extract_annotations_from_node(node, source)
            javadoc = self._extract_javadoc(node, source)
            class_id = f"{package}.{name}" if package else name

            results.append(
                ClassNode(
                    id=class_id,
                    name=name,
                    qualified_name=class_id,
                    type=raw_type,
                    file_path=file_path,
                    package=package,
                    annotations=annotations,
                    source_hash=source_hash,
                    javadoc=javadoc,
                )
            )

        return results

    def _extract_methods(
        self,
        tree,
        source: bytes,
        classes: list[ClassNode],
    ) -> list[MethodNode]:
        """Extract method declarations from AST."""
        nodes = self._find_nodes(tree.root_node, {"method_declaration"})
        results: list[MethodNode] = []

        # Build a quick lookup: class body node -> ClassNode
        class_body_map = self._build_class_body_map(tree, source, classes)

        for node in nodes:
            name_node = node.child_by_field_name("name")
            if name_node is None:
                continue
            name = self._get_text(name_node, source)

            # Return type
            type_node = node.child_by_field_name("type")
            return_type = self._get_text(type_node, source) if type_node else "void"

            # Parameters
            params = self._extract_parameters(node, source)

            def _param_type(param_str: str) -> str:
                parts = param_str.rsplit(" ", 1)
                return parts[0] if len(parts) > 1 else param_str

            param_types = [_param_type(p) for p in params if p.strip()]

            # Owning class
            class_node = self._find_enclosing_class(node, class_body_map)
            class_id = class_node.id if class_node else "unknown"

            method_id = f"{class_id}#{name}({','.join(param_types)})"
            qualified_name = f"{class_id}#{name}"
            signature = f"{name}({','.join(param_types)}):{return_type}"

            annotations = self._extract_annotations_from_node(node, source)
            javadoc = self._extract_javadoc(node, source)

            line_start = node.start_point[0] + 1  # 1-based
            line_end = node.end_point[0] + 1

            results.append(
                MethodNode(
                    id=method_id,
                    name=name,
                    qualified_name=qualified_name,
                    signature=signature,
                    return_type=return_type,
                    parameters=params,
                    annotations=annotations,
                    javadoc=javadoc,
                    line_start=line_start,
                    line_end=line_end,
                )
            )

        return results

    def _extract_variables(
        self,
        tree,
        source: bytes,
        classes: list[ClassNode],
    ) -> list[VariableNode]:
        """Extract field declarations and local variables from AST."""
        results: list[VariableNode] = []
        class_body_map = self._build_class_body_map(tree, source, classes)

        var_node_types = {
            "field_declaration": "field",
            "local_variable_declaration": "local",
            "formal_parameter": "parameter",
        }

        for var_type_str, scope in var_node_types.items():
            nodes = self._find_nodes(tree.root_node, {var_type_str})
            for node in nodes:
                class_node = self._find_enclosing_class(node, class_body_map)
                class_id = class_node.id if class_node else "unknown"

                if var_type_str == "formal_parameter":
                    # Each formal_parameter node is a single variable
                    type_node = node.child_by_field_name("type")
                    name_node = node.child_by_field_name("name")
                    if type_node is None or name_node is None:
                        continue
                    var_type = self._get_text(type_node, source)
                    var_name = self._get_text(name_node, source)
                    results.append(
                        VariableNode(
                            id=f"{class_id}#{var_name}",
                            name=var_name,
                            type=var_type,
                            scope=scope,
                        )
                    )
                else:
                    # field_declaration / local_variable_declaration may
                    # have multiple declarators
                    type_node = node.child_by_field_name("type")
                    if type_node is None:
                        # fall back: first named child that looks like a type
                        type_node = next(
                            (c for c in node.named_children if "type" in c.type), None
                        )
                    var_type = self._get_text(type_node, source) if type_node else "unknown"

                    declarators = self._find_nodes(node, {"variable_declarator"}, recursive=False)
                    for decl in declarators:
                        name_node = decl.child_by_field_name("name")
                        if name_node is None:
                            continue
                        var_name = self._get_text(name_node, source)
                        results.append(
                            VariableNode(
                                id=f"{class_id}#{var_name}",
                                name=var_name,
                                type=var_type,
                                scope=scope,
                            )
                        )

        return results

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------

    def _get_text(self, node, source: bytes) -> str:
        """Get UTF-8 text for a tree-sitter node."""
        if node is None:
            return ""
        return source[node.start_byte: node.end_byte].decode("utf-8", errors="replace")

    def _extract_javadoc(self, node, source: bytes) -> Optional[str]:
        """Extract JavaDoc comment immediately preceding a method/class node."""
        sib = node.prev_sibling  # use prev_sibling, not prev_named_sibling
        while sib is not None:
            if sib.type in ("block_comment",):
                text = self._get_text(sib, source)
                if text.startswith("/**"):
                    return text
                break  # found a non-javadoc block comment, stop
            elif sib.type in ("line_comment",):
                sib = sib.prev_sibling
                continue
            else:
                break  # found a non-comment node, stop
        return None

    def _extract_package(self, tree, source: bytes) -> str:
        """Extract the package name from the compilation unit."""
        for child in tree.root_node.children:
            if child.type == "package_declaration":
                # package_declaration children: 'package' keyword, scoped_identifier, ';'
                for pkg_child in child.named_children:
                    if pkg_child.type in (
                        "scoped_identifier",
                        "identifier",
                    ):
                        return self._get_text(pkg_child, source)
        return ""

    def _get_modifiers_node(self, node):
        """Return the modifiers child node (not always a named field in this grammar version)."""
        # First try field name lookup (may work in some grammar versions)
        mod = node.child_by_field_name("modifiers")
        if mod is not None:
            return mod
        # Fall back: find first child of type 'modifiers'
        for child in node.children:
            if child.type == "modifiers":
                return child
        return None

    def _extract_annotations_from_node(self, node, source: bytes) -> list[str]:
        """Extract annotation strings from a node's modifiers child."""
        annotations: list[str] = []
        modifiers_node = self._get_modifiers_node(node)
        if modifiers_node is None:
            return annotations
        for child in modifiers_node.children:
            if child.type in ("marker_annotation", "annotation"):
                annotations.append(self._get_text(child, source))
        return annotations

    def _has_abstract_modifier(self, node, source: bytes) -> bool:
        """Return True if the node's modifiers include 'abstract'."""
        modifiers_node = self._get_modifiers_node(node)
        if modifiers_node is None:
            return False
        for child in modifiers_node.children:
            if child.type == "abstract" or self._get_text(child, source) == "abstract":
                return True
        return False

    def _extract_parameters(self, method_node, source: bytes) -> list[str]:
        """Return list of 'Type name' strings for method parameters."""
        params: list[str] = []
        formal_params_node = method_node.child_by_field_name("parameters")
        if formal_params_node is None:
            return params
        for child in formal_params_node.named_children:
            if child.type == "formal_parameter":
                type_node = child.child_by_field_name("type")
                name_node = child.child_by_field_name("name")
                if type_node and name_node:
                    params.append(
                        f"{self._get_text(type_node, source)} {self._get_text(name_node, source)}"
                    )
        return params

    def _find_nodes(self, root, node_types: set[str], recursive: bool = True) -> list:
        """Walk the AST and collect all nodes whose type is in node_types."""
        results = []
        stack = list(root.children)
        while stack:
            node = stack.pop()
            if node.type in node_types:
                results.append(node)
            if recursive:
                stack.extend(node.children)
        return results

    def _build_class_body_map(self, tree, source: bytes, classes: list[ClassNode]) -> dict:
        """Map each class_body node id to its ClassNode for enclosing-class lookup."""
        body_map: dict[int, ClassNode] = {}
        class_decl_types = {"class_declaration", "interface_declaration", "enum_declaration"}
        decl_nodes = self._find_nodes(tree.root_node, class_decl_types)

        package = self._extract_package(tree, source)

        for decl_node in decl_nodes:
            name_node = decl_node.child_by_field_name("name")
            if name_node is None:
                continue
            name = self._get_text(name_node, source)
            class_id = f"{package}.{name}" if package else name
            # Find the matching ClassNode
            matching = next((c for c in classes if c.id == class_id), None)
            if matching is None:
                continue
            body_node = decl_node.child_by_field_name("body")
            if body_node is not None:
                body_map[body_node.id] = matching

        return body_map

    def _find_enclosing_class(self, node, class_body_map: dict):
        """Walk up the parent chain to find the enclosing ClassNode."""
        current = node.parent
        while current is not None:
            if current.id in class_body_map:
                return class_body_map[current.id]
            current = current.parent
        return None
