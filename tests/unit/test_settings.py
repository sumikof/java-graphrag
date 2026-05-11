"""Tests for config/settings.py"""
import pytest

from config.settings import Settings, get_settings


# ---------------------------------------------------------------------------
# Hermetic fixture: Settings reads both os.environ and a project-root .env
# via pydantic-settings, so default-value assertions must run in an
# environment with neither source present. Otherwise a developer who
# exports LLM_API_KEY, or who has a real .env in the repo root, will
# see spurious failures (and worse, leaked secrets in assertion output).
# ---------------------------------------------------------------------------

_SETTINGS_ENV_VARS = (
    "NEO4J_URI",
    "NEO4J_USERNAME",
    "NEO4J_PASSWORD",
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIMENSIONS",
    "EMBEDDING_BATCH_SIZE",
    "LOG_LEVEL",
)


@pytest.fixture(autouse=True)
def _hermetic_settings_env(monkeypatch, tmp_path):
    for var in _SETTINGS_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    # pydantic-settings resolves `env_file=".env"` relative to cwd, so
    # chdir to an empty tmp dir to prevent the project .env from loading.
    monkeypatch.chdir(tmp_path)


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


def test_settings_default_log_level():
    """Settings loads correct default for log_level."""
    s = Settings()
    assert s.log_level == "INFO"


def test_settings_log_level_from_env(monkeypatch):
    """Settings picks up LOG_LEVEL from environment."""
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    s = Settings()
    assert s.log_level == "DEBUG"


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
    assert isinstance(s.log_level, str)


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
