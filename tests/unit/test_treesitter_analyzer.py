"""Unit tests for TreeSitterAnalyzer."""

import pytest

from analyzers.treesitter_analyzer import AnalysisResult, TreeSitterAnalyzer

# ---------------------------------------------------------------------------
# Test Java source
# ---------------------------------------------------------------------------

JAVA_SOURCE = """\
package com.example;

import java.util.List;

/** User service class */
@Service
public class UserService {
    private UserRepository userRepository;

    /**
     * Find user by ID
     * @param userId the user ID
     */
    @Transactional
    public User findById(Long userId) {
        Long localVar = userId;
        return userRepository.findById(userId).orElseThrow();
    }

    private List<String> getNames() {
        return List.of();
    }
}
"""


@pytest.fixture
def analyzer():
    return TreeSitterAnalyzer()


@pytest.fixture
def java_file(tmp_path):
    """Write the test Java source to a temporary file."""
    f = tmp_path / "UserService.java"
    f.write_text(JAVA_SOURCE, encoding="utf-8")
    return f


# ---------------------------------------------------------------------------
# 1. analyze_file returns non-empty results
# ---------------------------------------------------------------------------


def test_analyze_file_returns_non_empty(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    assert isinstance(result, AnalysisResult)
    assert len(result.classes) > 0, "Expected at least one class"
    assert len(result.methods) > 0, "Expected at least one method"
    assert len(result.variables) > 0, "Expected at least one variable"


# ---------------------------------------------------------------------------
# 2. Correct class name and package
# ---------------------------------------------------------------------------


def test_class_name_and_package(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    class_names = [c.name for c in result.classes]
    assert "UserService" in class_names

    user_service = next(c for c in result.classes if c.name == "UserService")
    assert user_service.package == "com.example"
    assert user_service.type == "class"


# ---------------------------------------------------------------------------
# 3. Method extraction with correct signature
# ---------------------------------------------------------------------------


def test_method_findById_extracted(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    method_names = [m.name for m in result.methods]
    assert "findById" in method_names

    find_by_id = next(m for m in result.methods if m.name == "findById")
    # Signature should contain method name and parameter type
    assert "findById" in find_by_id.signature
    assert "Long" in find_by_id.signature
    # Return type
    assert find_by_id.return_type == "User"
    # Parameters
    assert len(find_by_id.parameters) == 1
    assert "Long" in find_by_id.parameters[0]
    assert "userId" in find_by_id.parameters[0]


# ---------------------------------------------------------------------------
# 4. Field variable with scope "field"
# ---------------------------------------------------------------------------


def test_field_variable_scope(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    field_names = [v.name for v in result.variables if v.scope == "field"]
    assert "userRepository" in field_names

    repo_var = next(v for v in result.variables if v.name == "userRepository")
    assert repo_var.scope == "field"
    assert repo_var.type == "UserRepository"


# ---------------------------------------------------------------------------
# 5. JavaDoc extracted from findById
# ---------------------------------------------------------------------------


def test_javadoc_extracted(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    find_by_id = next((m for m in result.methods if m.name == "findById"), None)
    assert find_by_id is not None
    assert find_by_id.javadoc is not None
    assert len(find_by_id.javadoc) > 0
    # Should contain text from the docstring
    assert "Find user" in find_by_id.javadoc or "userId" in find_by_id.javadoc


def test_class_javadoc_extracted(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    user_service = next(c for c in result.classes if c.name == "UserService")
    assert user_service.javadoc is not None
    assert "User service class" in user_service.javadoc


def test_class_javadoc_none_when_absent(analyzer, tmp_path):
    """A class with no preceding /** ... */ block comment has javadoc=None."""
    src = (
        "package com.example;\n"
        "public class NoDocClass {}\n"
    )
    f = tmp_path / "NoDocClass.java"
    f.write_text(src, encoding="utf-8")
    result = analyzer.analyze_file(f)
    no_doc = next(c for c in result.classes if c.name == "NoDocClass")
    assert no_doc.javadoc is None


def test_class_javadoc_ignores_plain_block_comment(analyzer, tmp_path):
    """A /* ... */ (non-Javadoc) comment before a class must not be captured."""
    src = (
        "package com.example;\n"
        "/* just a note, not javadoc */\n"
        "public class PlainCommentClass {}\n"
    )
    f = tmp_path / "PlainCommentClass.java"
    f.write_text(src, encoding="utf-8")
    result = analyzer.analyze_file(f)
    cls = next(c for c in result.classes if c.name == "PlainCommentClass")
    assert cls.javadoc is None


# ---------------------------------------------------------------------------
# 6. source_hash is non-empty hex string
# ---------------------------------------------------------------------------


def test_source_hash(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    assert isinstance(result.source_hash, str)
    assert len(result.source_hash) == 64  # SHA-256 hex = 64 chars
    # Must be valid hex
    int(result.source_hash, 16)


# ---------------------------------------------------------------------------
# 7. analyze_directory discovers java files
# ---------------------------------------------------------------------------


def test_analyze_directory(analyzer, tmp_path):
    sub = tmp_path / "com" / "example"
    sub.mkdir(parents=True)
    (sub / "UserService.java").write_text(JAVA_SOURCE, encoding="utf-8")
    (sub / "Readme.txt").write_text("not java", encoding="utf-8")

    results = analyzer.analyze_directory(tmp_path)
    assert len(results) == 1
    assert any(c.name == "UserService" for r in results for c in r.classes)


# ---------------------------------------------------------------------------
# 8. Class annotations extracted
# ---------------------------------------------------------------------------


def test_class_annotations(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    user_service = next(c for c in result.classes if c.name == "UserService")
    assert any("Service" in ann for ann in user_service.annotations)


# ---------------------------------------------------------------------------
# 9. Method annotations extracted
# ---------------------------------------------------------------------------


def test_method_annotations(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    find_by_id = next(m for m in result.methods if m.name == "findById")
    assert any("Transactional" in ann for ann in find_by_id.annotations)


# ---------------------------------------------------------------------------
# 10. Line numbers are set
# ---------------------------------------------------------------------------


def test_method_line_numbers(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    find_by_id = next(m for m in result.methods if m.name == "findById")
    assert find_by_id.line_start is not None
    assert find_by_id.line_end is not None
    assert find_by_id.line_start < find_by_id.line_end


# ---------------------------------------------------------------------------
# 11. ClassNode id format
# ---------------------------------------------------------------------------


def test_class_id_format(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    user_service = next(c for c in result.classes if c.name == "UserService")
    assert user_service.id == "com.example.UserService"
    assert user_service.qualified_name == "com.example.UserService"


# ---------------------------------------------------------------------------
# 12. MethodNode id format
# ---------------------------------------------------------------------------


def test_method_id_format(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    find_by_id = next(m for m in result.methods if m.name == "findById")
    assert find_by_id.id.startswith("com.example.UserService#findById")


# ---------------------------------------------------------------------------
# 13. Local variable extracted
# ---------------------------------------------------------------------------


def test_local_variable_extracted(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    local_vars = [v for v in result.variables if v.scope == "local"]
    local_names = [v.name for v in local_vars]
    assert "localVar" in local_names
