from typesafe_sdk import Noul, TypeSafeClient, TypeSafeError

from yak.backends.base import ModeClassifier
from yak.errors import YakError
from yak.models import ModeDecision

DEFAULT_JEV_MODEL = "jev-latest"

# noul は yes の確率 (0〜1)。この帯の外なら即決、中なら不確実とみなして
# フォールバックに委ねる (ドキュメントの推奨値 >0.7 / <0.3 に従う)。
YES_THRESHOLD = 0.7
NO_THRESHOLD = 0.3

_HEADWORD_QUESTION = Noul(
    instructions=(
        "Is the input a dictionary headword: a single word, or a short set "
        "phrase that belongs in a dictionary as an entry, such as an idiom, "
        "phrasal verb, or compound (e.g. 'look up', 'in spite of', '猫')? "
        "Sentences and free-form text are not dictionary headwords. "
        "The input may be in any language."
    )
)


class JevClassifier:
    """ModeClassifier の TypeSafe Jev 実装。

    生成ではなく型付き判定 (noul) を返すモデルなので、gpt-5-nano での
    分類より速く安い。確率が不確実帯に落ちた場合は fallback (通常は
    OpenAI 分類器) に委ね、fallback がなければ 0.5 を境に決める。
    """

    def __init__(
        self,
        client: TypeSafeClient,
        model: str = DEFAULT_JEV_MODEL,
        *,
        fallback: ModeClassifier | None = None,
    ) -> None:
        self._client = client
        self._model = model
        self._fallback = fallback

    def classify(self, text: str) -> ModeDecision:
        try:
            response = self._client.system_one(
                text, {"headword": _HEADWORD_QUESTION}, model=self._model
            )
        except TypeSafeError as e:
            raise YakError(f"TypeSafe API error: {e}") from e
        probability = response.nouls["headword"].noul
        if probability >= YES_THRESHOLD:
            return ModeDecision(is_dictionary_entry=True)
        if probability <= NO_THRESHOLD:
            return ModeDecision(is_dictionary_entry=False)
        if self._fallback is not None:
            return self._fallback.classify(text)
        return ModeDecision(is_dictionary_entry=probability >= 0.5)
