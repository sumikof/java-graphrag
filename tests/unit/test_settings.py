"""Tests for config/settings.py"""
import pytest

from config.settings import Settings, get_settings


# ---------------------------------------------------------------------------
# Default values
# ---------------------------------------------------------------------------

def test_settings_default_neo4j_uri():
    """Settings loads correct default for neo4j_uri."""
    s = Settings()
    assert s.neo4j_uri == "bolt://localhost:7687"


def test_settings_default_neo4j_username():
    """Settings loads correct default for neo4j_username."""
    s = Settings()
    assert s.neo4j_username == "neo4j"


def test_settings_default_neo4j_password():
    """Settings loads correct default for neo4j_password."""
    s = Settings()
    assert s.neo4j_password == "password"


def test_settings_default_llm_api_key():
    """Settings loads correct default for llm_api_key (empty string)."""
    s = Settings()
    assert s.llm_api_key == ""


def test_settings_default_llm_base_url():
    """Settings loads correct default for llm_base_url."""
    s = Settings()
    assert s.llm_base_url == "https://api.openai.com/v1"


def test_settings_default_embedding_model():
    """Settings loads correct default for embedding_model."""
    s = Settings()
    assert s.embedding_model == "text-embedding-3-small"


def test_settings_default_embedding_dimensions():
    """Settings loads correct default for embedding_dimensions."""
    s = Settings()
    assert s.embedding_dimensions == 1536


def test_settings_default_embedding_batch_size():
    """Settings loads correct default for embedding_batch_size."""
    s = Settings()
    assert s.embedding_batch_size == 100


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

def test_settings_field_types():
    """Settings fields have correct types."""
    s = Settings()
    assert isinstance(s.neo4j_uri, str)
    assert isinstance(s.neo4j_username, str)
    assert isinstance(s.neo4j_password, str)
    assert isinstance(s.llm_api_key, str)
    assert isinstance(s.llm_base_url, str)
    assert isinstance(s.embedding_model, str)
    assert isinstance(s.embedding_dimensions, int)
    assert isinstance(s.embedding_batch_size, int)


# ---------------------------------------------------------------------------
# Override via constructor
# ---------------------------------------------------------------------------

def test_settings_override_neo4j_uri():
    """Settings can have neo4j_uri overridden."""
    s = Settings(neo4j_uri="bolt://remotehost:7687")
    assert s.neo4j_uri == "bolt://remotehost:7687"


def test_settings_override_embedding_dimensions():
    """Settings can have embedding_dimensions overridden."""
    s = Settings(embedding_dimensions=768)
    assert s.embedding_dimensions == 768


# ---------------------------------------------------------------------------
# get_settings factory
# ---------------------------------------------------------------------------

def test_get_settings_returns_settings_instance():
    """get_settings() returns a Settings instance."""
    s = get_settings()
    assert isinstance(s, Settings)


def test_get_settings_has_defaults():
    """get_settings() returns a Settings instance with expected defaults."""
    s = get_settings()
    assert s.neo4j_uri == "bolt://localhost:7687"
    assert s.embedding_dimensions == 1536
