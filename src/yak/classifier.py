import sys

from yak.backends.base import ModeClassifier
from yak.models import ModeDecision


def heuristic_headword(text: str) -> bool | None:
    """API を呼ばずに見出し語と即決できるなら True、持ち越しなら None を返す。

    空白を含まないラテン文字だけの 1 トークンは明らかに単語なので即決する
    (gpt-5-nano が 'citation' のような普通の単語を文と誤判定する事故を防ぐ)。
    日本語などの空白で区切られない文字体系は 1 トークンでも文になり得るため
    ここでは判定せず、分類器に委ねる。
    """
    token = text.strip()
    if not token or any(ch.isspace() for ch in token):
        return None
    # ハイフン・アポストロフィつきの複合語 (mother-in-law, don't) も 1 語扱い
    core = token.replace("-", "").replace("'", "").replace("’", "")
    if core and core.isascii() and core.isalpha():
        return True
    return None


class HeuristicClassifier:
    """ヒューリスティクスで即決し、できないときだけ inner に委ねる ModeClassifier。

    verbose のとき、即決した場合だけその旨を stderr に出す (--verbose 用)。
    """

    def __init__(self, inner: ModeClassifier, *, verbose: bool = False) -> None:
        self._inner = inner
        self._verbose = verbose

    def classify(self, text: str) -> ModeDecision:
        decided = heuristic_headword(text)
        if decided is not None:
            if self._verbose:
                mode = "dictionary" if decided else "translation"
                print(f"yak: classifier: heuristic → {mode}", file=sys.stderr)
            return ModeDecision(is_dictionary_entry=decided)
        return self._inner.classify(text)
