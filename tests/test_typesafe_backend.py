from types import SimpleNamespace
from typing import Any, cast

import pytest
from typesafe_sdk import TypeSafeClient, TypeSafeError

from yak.backends.typesafe import JevClassifier
from yak.errors import YakError
from yak.models import ModeDecision


class _FakeClient:
    """TypeSafe クライアントの代役。system_one() 呼び出しを記録して固定確率を返す。"""

    def __init__(self, noul: float) -> None:
        self._noul = noul
        self.calls: list[dict[str, Any]] = []

    def system_one(
        self, state: Any, questions: Any, *, model: Any = None, **kwargs: Any
    ) -> Any:
        self.calls.append({"state": state, "questions": questions, "model": model})
        return SimpleNamespace(nouls={"headword": SimpleNamespace(noul=self._noul)})


class _FakeClientRaisingError:
    def system_one(self, *args: Any, **kwargs: Any) -> Any:
        raise TypeSafeError("boom")


class _FakeFallback:
    def __init__(self, is_dictionary_entry: bool) -> None:
        self.decision = is_dictionary_entry
        self.classify_calls: list[str] = []

    def classify(self, text: str) -> ModeDecision:
        self.classify_calls.append(text)
        return ModeDecision(is_dictionary_entry=self.decision)


def _classifier(noul: float, **kwargs: Any) -> tuple[JevClassifier, _FakeClient]:
    fake = _FakeClient(noul)
    return JevClassifier(cast(TypeSafeClient, fake), **kwargs), fake


def test_high_probability_is_headword() -> None:
    classifier, fake = _classifier(0.95)
    assert classifier.classify("citation").is_dictionary_entry is True
    call = fake.calls[0]
    assert call["state"] == "citation"
    assert call["model"] == "jev-latest"
    assert "headword" in call["questions"]


def test_low_probability_is_not_headword() -> None:
    classifier, _ = _classifier(0.05)
    assert classifier.classify("I have a cat.").is_dictionary_entry is False


def test_uncertain_probability_uses_fallback() -> None:
    fallback = _FakeFallback(is_dictionary_entry=True)
    classifier, _ = _classifier(0.5, fallback=fallback)
    assert classifier.classify("look up").is_dictionary_entry is True
    assert fallback.classify_calls == ["look up"]


def test_certain_probability_skips_fallback() -> None:
    fallback = _FakeFallback(is_dictionary_entry=False)
    classifier, _ = _classifier(0.9, fallback=fallback)
    assert classifier.classify("citation").is_dictionary_entry is True
    assert fallback.classify_calls == []


@pytest.mark.parametrize(
    ("noul", "expected"), [(0.69, True), (0.5, True), (0.49, False), (0.31, False)]
)
def test_uncertain_probability_without_fallback_splits_at_half(
    noul: float, expected: bool
) -> None:
    classifier, _ = _classifier(noul)
    assert classifier.classify("look up").is_dictionary_entry is expected


def test_custom_model_is_passed_through() -> None:
    classifier, fake = _classifier(0.9, model="jev-1.13.0")
    classifier.classify("citation")
    assert fake.calls[0]["model"] == "jev-1.13.0"


def test_verbose_logs_probability_to_stderr(
    capsys: pytest.CaptureFixture[str],
) -> None:
    classifier, _ = _classifier(0.93, verbose=True)
    classifier.classify("citation")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "yak: classifier: jev(jev-latest) noul=0.93 → dictionary\n"


def test_verbose_logs_fallback_to_stderr(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fallback = _FakeFallback(is_dictionary_entry=True)
    classifier, _ = _classifier(0.5, fallback=fallback, verbose=True)
    classifier.classify("look up")
    err = capsys.readouterr().err
    assert "noul=0.50 → uncertain, falling back" in err


def test_non_verbose_is_silent(capsys: pytest.CaptureFixture[str]) -> None:
    classifier, _ = _classifier(0.93)
    classifier.classify("citation")
    assert capsys.readouterr().err == ""


def test_wraps_typesafe_error() -> None:
    classifier = JevClassifier(cast(TypeSafeClient, _FakeClientRaisingError()))
    with pytest.raises(YakError, match="TypeSafe API error"):
        classifier.classify("citation")
