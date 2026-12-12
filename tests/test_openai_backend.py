from typing import Any, cast

import pytest
from openai import OpenAI, OpenAIError

from yak.backends.openai import (
    DEFAULT_CLASSIFIER_MODEL,
    DEFAULT_CLASSIFIER_REASONING_EFFORT,
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    OpenAIBackend,
    language_instruction,
)
from yak.errors import YakError
from yak.models import (
    AnswerResult,
    DictionaryResult,
    ModeDecision,
    Pronunciation,
    TranslationResult,
)


def test_language_instruction_both_specified() -> None:
    text = language_instruction("English", "French")
    assert "English" in text
    assert "French" in text


def test_language_instruction_to_only() -> None:
    text = language_instruction(None, "German")
    assert "German" in text
    assert "detect" in text.lower()


def test_language_instruction_from_only() -> None:
    text = language_instruction("French", None)
    assert "French" in text
    assert "Japanese" in text


def test_language_instruction_none() -> None:
    text = language_instruction(None, None)
    assert "Japanese" in text
    assert "English" in text


class _FakeMessage:
    def __init__(self, parsed: Any) -> None:
        self.parsed = parsed


class _FakeChoice:
    def __init__(self, parsed: Any) -> None:
        self.message = _FakeMessage(parsed)


class _FakeCompletion:
    def __init__(self, parsed: Any) -> None:
        self.choices = [_FakeChoice(parsed)]


class _FakeClient:
    """OpenAI クライアントの代役。parse() 呼び出しを記録して固定値を返す。"""

    def __init__(self, parsed: Any) -> None:
        self.calls: list[dict[str, Any]] = []
        outer = self

        class _Completions:
            def parse(self, **kwargs: Any) -> _FakeCompletion:
                outer.calls.append(kwargs)
                return _FakeCompletion(parsed)

        class _Chat:
            completions = _Completions()

        self.chat = _Chat()


class _FakeClientRaisingError:
    """OpenAI クライアントの代役。parse() 呼び出しで OpenAIError を raise する。"""

    def __init__(self) -> None:
        class _Completions:
            def parse(self, **kwargs: Any) -> Any:
                raise OpenAIError("boom")

        class _Chat:
            completions = _Completions()

        self.chat = _Chat()


def _backend(parsed: Any) -> tuple[OpenAIBackend, _FakeClient]:
    fake = _FakeClient(parsed)
    return OpenAIBackend(cast(OpenAI, fake), "test-model"), fake


def test_translate_returns_parsed_result() -> None:
    expected = TranslationResult(
        detected_source_language="English", translated_text="こんにちは"
    )
    backend, fake = _backend(expected)
    result = backend.translate("hello", None, None, None)
    assert result == expected
    call = fake.calls[0]
    assert call["model"] == "test-model"
    assert call["response_format"] is TranslationResult
    assert call["messages"][1] == {"role": "user", "content": "hello"}


def test_translate_includes_extra_instruction() -> None:
    expected = TranslationResult(
        detected_source_language="English", translated_text="こんにちは"
    )
    backend, fake = _backend(expected)
    backend.translate("hello", None, None, "Use polite form.")
    system = fake.calls[0]["messages"][0]["content"]
    assert "Use polite form." in system


def test_lookup_returns_parsed_result() -> None:
    expected = DictionaryResult(
        meanings=["猫"],
        pronunciation=Pronunciation(katakana="キャット", ipa="/kæt/"),
        examples=["I have a cat."],
    )
    backend, fake = _backend(expected)
    result = backend.lookup("cat", None, None, None)
    assert result == expected
    assert fake.calls[0]["response_format"] is DictionaryResult


def test_ask_returns_parsed_result() -> None:
    expected = AnswerResult(answer="It is a greeting.")
    backend, fake = _backend(expected)
    result = backend.ask("What does it mean?", None, None)
    assert result == expected
    call = fake.calls[0]
    assert call["response_format"] is AnswerResult
    assert call["messages"][1] == {"role": "user", "content": "What does it mean?"}
    assert "Recent session exchanges" not in call["messages"][0]["content"]


def test_ask_includes_context_in_system() -> None:
    backend, fake = _backend(AnswerResult(answer="ok"))
    backend.ask("why?", "Input: hello\nOutput: こんにちは", None)
    system = fake.calls[0]["messages"][0]["content"]
    assert "Input: hello" in system
    assert "Output: こんにちは" in system


def test_ask_includes_extra_instruction() -> None:
    backend, fake = _backend(AnswerResult(answer="ok"))
    backend.ask("why?", None, "Use polite form.")
    system = fake.calls[0]["messages"][0]["content"]
    assert "Use polite form." in system


def test_translate_raises_yak_error_on_none_parsed() -> None:
    backend, _ = _backend(None)
    with pytest.raises(YakError):
        backend.translate("hello", None, None, None)


def test_translate_wraps_openai_error() -> None:
    fake = _FakeClientRaisingError()
    backend = OpenAIBackend(cast(OpenAI, fake), "test-model")
    with pytest.raises(YakError, match="OpenAI API error"):
        backend.translate("hello", None, None, None)


def test_default_models() -> None:
    assert DEFAULT_MODEL == "gpt-6-luna"
    assert DEFAULT_CLASSIFIER_MODEL == "gpt-5-nano"


def test_default_reasoning_efforts() -> None:
    assert DEFAULT_REASONING_EFFORT == "none"
    assert DEFAULT_CLASSIFIER_REASONING_EFFORT == "minimal"


def test_backend_default_reasoning_effort_is_none() -> None:
    backend, fake = _backend(
        TranslationResult(
            detected_source_language="English", translated_text="こんにちは"
        )
    )
    backend.translate("hello", None, None, None)
    assert fake.calls[0]["reasoning_effort"] == "none"


def test_reasoning_effort_is_passed_through() -> None:
    fake = _FakeClient(ModeDecision(is_dictionary_entry=True))
    backend = OpenAIBackend(cast(OpenAI, fake), "test-model", "high")
    backend.classify("cat")
    assert fake.calls[0]["reasoning_effort"] == "high"


def test_classify_returns_parsed_result() -> None:
    expected = ModeDecision(is_dictionary_entry=True)
    backend, fake = _backend(expected)
    result = backend.classify("cat")
    assert result == expected
    call = fake.calls[0]
    assert call["model"] == "test-model"
    assert call["response_format"] is ModeDecision
    assert call["messages"][1] == {"role": "user", "content": "cat"}
