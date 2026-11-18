import pytest

from yak.classifier import HeuristicClassifier, heuristic_headword
from yak.models import ModeDecision


@pytest.mark.parametrize(
    "text",
    ["citation", "cat", "Serendipity", "mother-in-law", "don't", "  hello  "],
)
def test_heuristic_decides_single_latin_word(text: str) -> None:
    assert heuristic_headword(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "hello world",  # 複数語は熟語かもしれないので持ち越し
        "look up",
        "猫",  # 空白で区切られない文字体系は持ち越し
        "明日は雨が降る",
        "Hello!",  # 記号つきは単語と断定できない
        "café",  # 非 ASCII ラテン文字は保守的に持ち越し
        "3rd",
        "",
        "   ",
    ],
)
def test_heuristic_defers_ambiguous_input(text: str) -> None:
    assert heuristic_headword(text) is None


class _FakeInner:
    def __init__(self, is_dictionary_entry: bool) -> None:
        self.decision = is_dictionary_entry
        self.classify_calls: list[str] = []

    def classify(self, text: str) -> ModeDecision:
        self.classify_calls.append(text)
        return ModeDecision(is_dictionary_entry=self.decision)


def test_heuristic_classifier_short_circuits_without_inner_call() -> None:
    inner = _FakeInner(is_dictionary_entry=False)
    classifier = HeuristicClassifier(inner)
    assert classifier.classify("citation").is_dictionary_entry is True
    assert inner.classify_calls == []


def test_heuristic_classifier_delegates_when_undecided() -> None:
    inner = _FakeInner(is_dictionary_entry=False)
    classifier = HeuristicClassifier(inner)
    assert classifier.classify("明日は雨が降る").is_dictionary_entry is False
    assert inner.classify_calls == ["明日は雨が降る"]


def test_verbose_logs_heuristic_decision_to_stderr(
    capsys: pytest.CaptureFixture[str],
) -> None:
    classifier = HeuristicClassifier(
        _FakeInner(is_dictionary_entry=False), verbose=True
    )
    classifier.classify("citation")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "yak: classifier: heuristic → dictionary\n"


def test_verbose_is_silent_when_delegating(
    capsys: pytest.CaptureFixture[str],
) -> None:
    classifier = HeuristicClassifier(
        _FakeInner(is_dictionary_entry=False), verbose=True
    )
    classifier.classify("明日は雨が降る")
    assert capsys.readouterr().err == ""


def test_non_verbose_is_silent(capsys: pytest.CaptureFixture[str]) -> None:
    classifier = HeuristicClassifier(_FakeInner(is_dictionary_entry=False))
    classifier.classify("citation")
    assert capsys.readouterr().err == ""
