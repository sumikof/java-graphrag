"""Tests for LLMReporter."""

from unittest.mock import MagicMock, patch

import pytest

from query_engine.llm_reporter import LLMReporter


@pytest.fixture
def mock_openai():
    with patch("query_engine.llm_reporter.OpenAI") as mock_cls:
        mock_instance = MagicMock()
        mock_cls.return_value = mock_instance
        # Set up chain: client.chat.completions.create(...).choices[0].message.content
        mock_response = MagicMock()
        mock_response.choices[0].message.content = "Analysis report text"
        mock_instance.chat.completions.create.return_value = mock_response
        yield mock_cls, mock_instance


@pytest.fixture
def reporter(mock_openai):
    return LLMReporter(api_key="test-key", base_url="http://localhost", model="gpt-4o")


def test_generate_report_returns_string(reporter):
    result = reporter.generate_report(
        question="What methods are affected?",
        seed_nodes=[{"id": "m1", "name": "pay"}],
        impacted_nodes=[],
        documents=[],
        tables=[],
    )
    assert isinstance(result, str)


def test_generate_report_returns_llm_content(reporter, mock_openai):
    _, mock_instance = mock_openai
    mock_instance.chat.completions.create.return_value.choices[0].message.content = "My report"
    result = reporter.generate_report(
        question="test question",
        seed_nodes=[],
        impacted_nodes=[],
        documents=[],
        tables=[],
    )
    assert result == "My report"


def test_generate_report_prompt_contains_question(reporter, mock_openai):
    _, mock_instance = mock_openai
    reporter.generate_report(
        question="How does payment work?",
        seed_nodes=[],
        impacted_nodes=[],
        documents=[],
        tables=[],
    )
    create_call = mock_instance.chat.completions.create.call_args
    messages = create_call.kwargs["messages"] if create_call.kwargs else create_call[1]["messages"]
    user_msg = next(m for m in messages if m["role"] == "user")
    assert "How does payment work?" in user_msg["content"]


def test_generate_report_has_system_message(reporter, mock_openai):
    _, mock_instance = mock_openai
    reporter.generate_report(
        question="test",
        seed_nodes=[],
        impacted_nodes=[],
        documents=[],
        tables=[],
    )
    create_call = mock_instance.chat.completions.create.call_args
    messages = create_call.kwargs["messages"] if create_call.kwargs else create_call[1]["messages"]
    system_msgs = [m for m in messages if m["role"] == "system"]
    assert len(system_msgs) == 1


def test_generate_report_uses_specified_model(mock_openai):
    _, mock_instance = mock_openai
    reporter = LLMReporter(api_key="k", base_url="http://x", model="custom-model")
    reporter.generate_report(
        question="q",
        seed_nodes=[],
        impacted_nodes=[],
        documents=[],
        tables=[],
    )
    create_call = mock_instance.chat.completions.create.call_args
    # Support both positional and keyword call styles
    all_kwargs = {**create_call.kwargs}
    if create_call.args:
        all_kwargs["model"] = all_kwargs.get("model") or create_call.args[0]
    model_used = all_kwargs.get("model")
    assert model_used == "custom-model"


def test_generate_report_includes_seed_nodes_in_prompt(reporter, mock_openai):
    _, mock_instance = mock_openai
    reporter.generate_report(
        question="test",
        seed_nodes=[{"id": "m1", "name": "processPayment"}],
        impacted_nodes=[],
        documents=[],
        tables=[],
    )
    create_call = mock_instance.chat.completions.create.call_args
    messages = create_call.kwargs["messages"] if create_call.kwargs else create_call[1]["messages"]
    user_msg = next(m for m in messages if m["role"] == "user")
    assert "processPayment" in user_msg["content"]
