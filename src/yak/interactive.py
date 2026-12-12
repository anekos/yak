import sys
from collections.abc import Callable
from typing import Literal

from yak.backends.base import (
    DictionaryProvider,
    ModeClassifier,
    QuestionAnswerer,
    Translator,
)
from yak.cache import cache_reads_bypassed
from yak.errors import YakError
from yak.render import oneline_text, render_dictionary

Mode = Literal["dictionary", "translation", "auto"]

# 質問モードに渡すセッション文脈の上限(プロンプトの肥大化を防ぐ)。
MAX_CONTEXT_ENTRIES = 20

_MODE_COMMANDS: dict[str, Mode] = {
    "d": "dictionary",
    "t": "translation",
    "auto": "auto",
}
_MODE_LABELS: dict[Mode, str] = {
    "dictionary": "辞書",
    "translation": "翻訳",
    "auto": "自動判定",
}
COMMAND_HELP = """\
:d / :t / :auto  モードを辞書 / 翻訳 / 自動判定に切り替える
:from [LANG]     原文の言語を指定する(省略で自動)
:to [LANG]       訳先の言語を指定する(省略で自動)
:retry / :r      直前の入力をキャッシュを使わずにやり直す
:help            このヘルプを表示する"""


class InteractiveSession:
    """対話モードの 1 セッション。

    `!` prefix でシステムプロンプトを追記、`?` prefix でセッションの文脈を
    踏まえた質問、`:` prefix でモードや言語の切り替えができる。
    """

    def __init__(
        self,
        backend: Translator | DictionaryProvider,
        *,
        mode: Mode,
        classifier: ModeClassifier | None,
        from_lang: str | None,
        to_lang: str | None,
        oneline: bool = False,
    ) -> None:
        self._backend = backend
        self._mode = mode
        self._classifier = classifier
        self._from_lang = from_lang
        self._to_lang = to_lang
        self._oneline = oneline
        self._instructions: list[str] = []
        self._context: list[tuple[str, str]] = []
        # :retry 用。直前に処理した入力と、その結果を文脈に積んだかどうか。
        self._last_input: str | None = None
        self._last_remembered = False

    def handle_line(self, line: str) -> str:
        line = line.strip()
        if line.startswith(":"):
            return self._command(line[1:].strip())
        if line == "!":
            self._instructions.clear()
            return "[system prompt をクリアしました]"
        if line.startswith("!"):
            instruction = line[1:].strip()
            self._instructions.append(instruction)
            return f"[system prompt 追加] {instruction}"
        self._last_input = line
        self._last_remembered = False
        return self._process(line)

    def _process(self, line: str) -> str:
        extra = "\n".join(self._instructions) if self._instructions else None
        if line.startswith("?"):
            return self._answer(line[1:].strip(), extra)
        if self._use_dictionary(line):
            if not isinstance(self._backend, DictionaryProvider):
                raise YakError("this backend does not support dictionary mode")
            rendered = render_dictionary(
                self._backend.lookup(line, self._from_lang, self._to_lang, extra),
                oneline=self._oneline,
            )
            self._remember(line, rendered)
            return rendered
        if not isinstance(self._backend, Translator):
            raise YakError("this backend does not support translation mode")
        translated = self._backend.translate(
            line, self._from_lang, self._to_lang, extra
        ).translated_text
        output = oneline_text(translated) if self._oneline else translated
        self._remember(line, output)
        return output

    def _command(self, command: str) -> str:
        name, _, arg = command.partition(" ")
        arg = arg.strip()
        if name in _MODE_COMMANDS and not arg:
            mode = _MODE_COMMANDS[name]
            if mode == "auto" and self._classifier is None:
                raise YakError("auto mode requires a classifier")
            self._mode = mode
            return f"[モード: {_MODE_LABELS[mode]}]"
        if name == "from":
            self._from_lang = arg or None
            return f"[原文の言語: {arg or '自動'}]"
        if name == "to":
            self._to_lang = arg or None
            return f"[訳先の言語: {arg or '自動'}]"
        if name in ("retry", "r") and not arg:
            return self._retry()
        if name == "help" and not arg:
            return COMMAND_HELP
        raise YakError(f"unknown command: :{command} (:help でコマンド一覧)")

    def _retry(self) -> str:
        """直前の入力を、現在のモード・言語・追加指示で、キャッシュを読まずに再実行する。

        モード判定のキャッシュも読まないので、判定ミスもやり直しの対象になる。
        失敗した結果が文脈に残らないよう、積んでいた分は取り除いてから実行する。
        """
        if self._last_input is None:
            raise YakError("やり直す入力がありません")
        if self._last_remembered:
            self._context.pop()
            self._last_remembered = False
        with cache_reads_bypassed():
            return self._process(self._last_input)

    def _answer(self, question: str, extra: str | None) -> str:
        if not question:
            raise YakError("? の後に質問を入力してください")
        if not isinstance(self._backend, QuestionAnswerer):
            raise YakError("this backend does not support question mode")
        answer = self._backend.ask(question, self._context_text(), extra).answer
        output = oneline_text(answer) if self._oneline else answer
        self._remember(f"? {question}", output)
        return output

    def _remember(self, user_input: str, output: str) -> None:
        self._context.append((user_input, output))
        del self._context[:-MAX_CONTEXT_ENTRIES]
        self._last_remembered = True

    def _context_text(self) -> str | None:
        if not self._context:
            return None
        return "\n\n".join(
            f"Input: {user_input}\nOutput: {output}"
            for user_input, output in self._context
        )

    def _use_dictionary(self, text: str) -> bool:
        if self._mode == "dictionary":
            return True
        if self._mode == "translation":
            return False
        if self._classifier is None:
            raise YakError("auto mode requires a classifier")
        return self._classifier.classify(text).is_dictionary_entry


def run_interactive(
    session: InteractiveSession, *, input_fn: Callable[[str], str] = input
) -> None:
    while True:
        try:
            line = input_fn("yak> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line.strip():
            continue
        try:
            print(session.handle_line(line))
        except YakError as e:
            print(f"yak: {e}", file=sys.stderr)
