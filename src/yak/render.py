import json
import re

from pydantic import BaseModel

from yak.models import DictionaryResult


def render_dictionary(result: DictionaryResult, *, oneline: bool = False) -> str:
    if oneline:
        return result.meanings[0] if result.meanings else ""
    lines = ["意味:"]
    lines.extend(f"{i}. {meaning}" for i, meaning in enumerate(result.meanings, 1))
    lines.append("")
    lines.append("発音:")
    lines.append(f"{result.pronunciation.katakana} / {result.pronunciation.ipa}")
    lines.append("")
    lines.append("例文:")
    lines.extend(f"- {example}" for example in result.examples)
    return "\n".join(lines)


def oneline_text(text: str) -> str:
    return re.sub(r"\s*\n\s*", " ", text.strip())


def json_result(mode: str, result: BaseModel) -> str:
    """--json 用。どちらのモードで処理したかを "mode" に入れ、結果の各項目と並べる。"""
    return json.dumps({"mode": mode, **result.model_dump()}, ensure_ascii=False)
