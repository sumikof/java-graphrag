"""Unit tests for embedder.text_builder."""

from embedder.text_builder import (
    TEXT_BUILDERS,
    class_text,
    column_text,
    document_text,
    method_text,
    table_text,
    variable_text,
)


def test_class_text_combines_name_package_annotations_javadoc():
    props = {
        "name": "UserService",
        "package": "com.example",
        "annotations": ["@Service", "@Transactional"],
        "javadoc": "Handles user accounts.",
    }
    text = class_text(props)
    assert "UserService" in text
    assert "com.example" in text
    assert "@Service" in text
    assert "@Transactional" in text
    assert "Handles user accounts." in text


def test_class_text_handles_missing_optional_fields():
    text = class_text({"name": "Foo", "package": "p"})
    assert text == "Foo p"


def test_class_text_ignores_empty_annotations_list():
    text = class_text({"name": "Foo", "package": "p", "annotations": []})
    assert text == "Foo p"


def test_method_text_combines_name_signature_javadoc():
    text = method_text({"name": "findById", "signature": "findById(Long):User",
                        "javadoc": "Looks up a user."})
    assert "findById" in text
    assert "findById(Long):User" in text
    assert "Looks up a user." in text


def test_method_text_without_javadoc():
    text = method_text({"name": "x", "signature": "x():void"})
    assert text == "x x():void"


def test_variable_text_returns_name_and_type():
    assert variable_text({"name": "userId", "type": "Long"}) == "userId Long"


def test_table_text_combines_physical_logical_comment():
    text = table_text({"physical_name": "USER_MST", "logical_name": "ユーザーマスタ",
                       "comment": "users"})
    assert "USER_MST" in text and "ユーザーマスタ" in text and "users" in text


def test_table_text_with_only_physical_name():
    assert table_text({"physical_name": "USER_MST"}) == "USER_MST"


def test_column_text_combines_physical_logical_comment():
    text = column_text({"physical_name": "USER_ID", "logical_name": "ユーザーID",
                        "comment": "PK"})
    assert "USER_ID" in text and "ユーザーID" in text and "PK" in text


def test_document_text_combines_title_and_content():
    assert document_text({"title": "Design", "content": "Body."}) == "Design Body."


def test_text_builders_registry_covers_all_supported_types():
    expected = {"Class", "Method", "Variable", "Table", "Column", "Document"}
    assert set(TEXT_BUILDERS.keys()) == expected
    for fn in TEXT_BUILDERS.values():
        assert callable(fn)
