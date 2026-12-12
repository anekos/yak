#!/usr/bin/env python

import os
import sys

import click
from openai import OpenAI
from typesafe_sdk import TypeSafeClient

from yak.backends.base import DictionaryProvider, ModeClassifier
from yak.backends.openai import (
    DEFAULT_CLASSIFIER_MODEL,
    DEFAULT_CLASSIFIER_REASONING_EFFORT,
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    REASONING_EFFORTS,
    OpenAIBackend,
)
from yak.backends.typesafe import DEFAULT_JEV_MODEL, JevClassifier
from yak.cache import CachingBackend, clear_cache, open_cache
from yak.classifier import HeuristicClassifier
from yak.errors import YakError
from yak.history import readline_history
from yak.interactive import InteractiveSession, Mode, run_interactive
from yak.render import json_result, oneline_text, render_dictionary


def create_backend(
    model: str,
    *,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    read_cache: bool = True,
) -> CachingBackend:
    api_key = os.environ.get("OPENAI_API_KEY_FOR_YAK")
    if not api_key:
        raise YakError("environment variable OPENAI_API_KEY_FOR_YAK is not set")
    inner = OpenAIBackend(OpenAI(api_key=api_key), model, reasoning_effort)
    return CachingBackend(
        inner,
        open_cache(),
        namespace=f"openai:{model}:{reasoning_effort}",
        read_enabled=read_cache,
    )


def create_classifier(
    model: str,
    *,
    reasoning_effort: str = DEFAULT_CLASSIFIER_REASONING_EFFORT,
    read_cache: bool = True,
    verbose: bool = False,
) -> ModeClassifier:
    """モード自動判定用バックエンド。テストから独立に差し替えられるよう分離する。

    ヒューリスティクスで即決できない入力は、TYPESAFE_API_KEY_FOR_YAK が
    あれば Jev (判定特化モデル) で、なければ OpenAI (`model`) で判定する。
    Jev の確率が不確実帯のときも OpenAI にフォールバックする。
    """
    openai_classifier = create_backend(
        model, reasoning_effort=reasoning_effort, read_cache=read_cache
    )
    typesafe_key = os.environ.get("TYPESAFE_API_KEY_FOR_YAK")
    inner: ModeClassifier = openai_classifier
    if typesafe_key:
        inner = CachingBackend(
            JevClassifier(
                TypeSafeClient(api_key=typesafe_key),
                fallback=openai_classifier,
                verbose=verbose,
            ),
            open_cache(),
            namespace=f"typesafe:{DEFAULT_JEV_MODEL}",
            read_enabled=read_cache,
        )
    return HeuristicClassifier(inner, verbose=verbose)


@click.command(
    epilog=(
        "Interactive mode: run without TEXT from a terminal to translate "
        "line by line.\n\n"
        "\b\n"
        "  !INSTRUCTION  Add a session-only system prompt\n"
        "  !             Clear the added system prompts\n"
        "  ?QUESTION     Ask a question instead of translating\n"
        "                (the last 20 exchanges are passed as context)\n"
        "  :d / :t       Switch to dictionary / translation mode\n"
        "  :auto         Switch to mode auto-detection\n"
        "  :from [LANG]  Set the source language (empty for auto)\n"
        "  :to [LANG]    Set the target language (empty for auto)\n"
        "  :retry, :r    Redo the last input without reading the cache\n"
        "  :help         List these : commands\n"
        "  Ctrl-D/C      Quit\n\n"
        "Environment variables:\n\n"
        "\b\n"
        "  OPENAI_API_KEY_FOR_YAK    OpenAI API key (required)\n"
        "  TYPESAFE_API_KEY_FOR_YAK  TypeSafe API key; enables the Jev classifier"
    )
)
@click.option("--from", "-f", "from_lang", default=None, help="Source language")
@click.option("--to", "-t", "to_lang", default=None, help="Target language")
@click.option("--dictionary", "-d", is_flag=True, help="Force dictionary mode")
@click.option("--translator", is_flag=True, help="Force translation mode")
@click.option(
    "--model",
    "-m",
    envvar="YAK_MODEL",
    default=DEFAULT_MODEL,
    show_default=True,
    show_envvar=True,
    help="OpenAI model",
)
@click.option(
    "--classifier-model",
    envvar="YAK_CLASSIFIER_MODEL",
    default=DEFAULT_CLASSIFIER_MODEL,
    show_default=True,
    show_envvar=True,
    help="OpenAI model for mode auto-detection",
)
@click.option(
    "--reasoning-effort",
    "-r",
    envvar="YAK_REASONING_EFFORT",
    type=click.Choice(REASONING_EFFORTS),
    default=DEFAULT_REASONING_EFFORT,
    show_default=True,
    show_envvar=True,
    help="Reasoning depth for translation/dictionary; higher is slower",
)
@click.option(
    "--classifier-reasoning-effort",
    envvar="YAK_CLASSIFIER_REASONING_EFFORT",
    type=click.Choice(REASONING_EFFORTS),
    default=DEFAULT_CLASSIFIER_REASONING_EFFORT,
    show_default=True,
    show_envvar=True,
    help="Reasoning depth for mode auto-detection",
)
@click.option(
    "--no-cache", is_flag=True, help="Bypass cache reads (results are still saved)"
)
@click.option(
    "--clear-cache", "clear_cache_flag", is_flag=True, help="Clear the cache and exit"
)
@click.option("--oneline", "-1", "oneline", is_flag=True, help="Output a single line")
@click.option(
    "--json",
    "json_output",
    is_flag=True,
    help='Output the result as JSON with a "mode" field (not in interactive mode)',
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Log mode auto-detection decisions to stderr",
)
@click.argument("text", required=False)
def main(
    from_lang: str | None,
    to_lang: str | None,
    dictionary: bool,
    translator: bool,
    model: str,
    classifier_model: str,
    reasoning_effort: str,
    classifier_reasoning_effort: str,
    no_cache: bool,
    clear_cache_flag: bool,
    oneline: bool,
    json_output: bool,
    verbose: bool,
    text: str | None,
) -> None:
    """Translate TEXT (or stdin) with OpenAI."""
    try:
        if clear_cache_flag:
            count = clear_cache()
            click.echo(f"キャッシュをクリアしました ({count} 件)")
            return
        if dictionary and translator:
            raise YakError("cannot use --dictionary and --translator together")
        if json_output and oneline:
            raise YakError("cannot use --json and --oneline together")
        mode: Mode = (
            "dictionary" if dictionary else "translation" if translator else "auto"
        )
        if text is None:
            if sys.stdin.isatty():
                if json_output:
                    raise YakError("--json is not available in interactive mode")
                backend = create_backend(
                    model, reasoning_effort=reasoning_effort, read_cache=not no_cache
                )
                # :auto で途中から自動判定に切り替えられるよう、
                # モードによらず分類器を用意する (生成だけでは API を呼ばない)。
                classifier = create_classifier(
                    classifier_model,
                    reasoning_effort=classifier_reasoning_effort,
                    read_cache=not no_cache,
                    verbose=verbose,
                )
                with readline_history():
                    run_interactive(
                        InteractiveSession(
                            backend,
                            mode=mode,
                            classifier=classifier,
                            from_lang=from_lang,
                            to_lang=to_lang,
                            oneline=oneline,
                        )
                    )
                return
            text = sys.stdin.read().strip()
        if not text:
            raise YakError("no input text")
        backend = create_backend(
            model, reasoning_effort=reasoning_effort, read_cache=not no_cache
        )
        if mode == "auto":
            classifier = create_classifier(
                classifier_model,
                reasoning_effort=classifier_reasoning_effort,
                read_cache=not no_cache,
                verbose=verbose,
            )
            use_dictionary = classifier.classify(text).is_dictionary_entry
        else:
            use_dictionary = mode == "dictionary"
        if use_dictionary:
            if not isinstance(backend, DictionaryProvider):
                raise YakError("this backend does not support dictionary mode")
            entry = backend.lookup(text, from_lang, to_lang, None)
            if json_output:
                click.echo(json_result("dictionary", entry))
            else:
                click.echo(render_dictionary(entry, oneline=oneline))
        else:
            result = backend.translate(text, from_lang, to_lang, None)
            if json_output:
                click.echo(json_result("translation", result))
            else:
                translated = result.translated_text
                click.echo(oneline_text(translated) if oneline else translated)
    except YakError as e:
        click.echo(f"yak: {e}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
