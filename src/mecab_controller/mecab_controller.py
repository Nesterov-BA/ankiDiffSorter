# Copyright: Ren Tatsumoto <tatsu at autistici.org> and contributors
# License: GNU AGPL, version 3 or later; http://www.gnu.org/licenses/agpl.html
import dataclasses
import io
import re
from collections.abc import Iterable, Sequence
from itertools import batched
from typing import Optional

try:
    from .basic_mecab_controller import BasicMecabController, MecabProcessError
    from .basic_types import (
        COMPONENTS,
        Inflection,
        MecabParsedToken,
        PartOfSpeech,
        Separators,
    )
    from .format import format_output
    from .kana_conv import is_kana_str, to_hiragana, to_katakana
    from .lru_cache import LRUCache
    from .replace_mistakes import replace_mistakes
except ImportError:
    from basic_mecab_controller import BasicMecabController, MecabProcessError
    from basic_types import (
        COMPONENTS,
        Inflection,
        MecabParsedToken,
        PartOfSpeech,
        Separators,
    )
    from format import format_output
    from kana_conv import is_kana_str, to_hiragana, to_katakana
    from lru_cache import LRUCache
    from replace_mistakes import replace_mistakes


# Mecab
##########################################################################


def escape_text(text: str) -> str:
    """Strip characters that trip up mecab."""
    text = text.replace("\n", " ")
    text = text.replace("\uff5e", "~")
    text = re.sub(r"<[^<>]+>", "", text)
    text = re.sub(r"\[sound:[^]]+]", "", text)
    text = re.sub(r"\[\[type:[^]]+]]", "", text)
    return text.strip()


class MecabController:
    _mecab_args: list[str] = [
        "--node-format=" + Separators.component.join(component for component in COMPONENTS) + Separators.node,
        "--unk-format=" + COMPONENTS.word + Separators.component + COMPONENTS.pos_detail + Separators.node,
        "--eos-format=" + Separators.footer,
    ]
    _mecab: BasicMecabController
    _verbose: bool
    _cache: LRUCache[str, Sequence[MecabParsedToken]]

    def __init__(
        self,
        mecab_cmd: list[str] | None = None,
        mecab_args: list[str] | None = None,
        verbose: bool = False,
        cache_max_size: int = 1024,
    ) -> None:
        self._mecab = BasicMecabController(
            mecab_cmd=mecab_cmd,
            mecab_args=(mecab_args or self._mecab_args),
            verbose=verbose,
        )
        self._cache = LRUCache(cache_max_size)
        self._verbose = verbose

    def translate(self, expr: str) -> Sequence[MecabParsedToken]:
        try:
            return self._cache[expr]
        except KeyError:
            return self._cache.setdefault(expr, tuple(self._translate(expr)))

    def _translate(self, expr: str) -> Iterable[MecabParsedToken]:
        return self._parse(self._mecab.run(escape_text(expr)))

    def translate_many(
        self, expressions: Iterable[str], *, all_morphs: bool = False,
    ) -> Iterable[Sequence[MecabParsedToken]]:
        """Analyze in batches. Alternative nodes are not a sentence for contextual corrections."""
        parse = self._parse_tokens if all_morphs else self._parse
        for batch in batched(expressions, 256):
            output = self._mecab.run("\n".join(map(escape_text, batch)), all_morphs=all_morphs)
            sections = output.split(Separators.footer)
            if len(sections) != len(batch) + 1 or sections[-1]:
                raise MecabProcessError("MeCab returned an unexpected number of analyses.")
            for section in sections[:-1]:
                yield tuple(parse(section))

    def _parse(self, output: str) -> Iterable[MecabParsedToken]:
        for token in replace_mistakes(self._parse_tokens(output)):
            if self._verbose:
                print(*dataclasses.astuple(token), sep="\t")
            yield token

    def _parse_tokens(self, output: str) -> Iterable[MecabParsedToken]:
        """Parse the nodes of one expression."""
        for section in output.split(Separators.node):
            if not section:
                # ignore empty sections (can be at the end of a node)
                continue
            if section == Separators.footer:
                break
            components = section.split(Separators.component)
            # Keep accepting the previous five-field format and surface-only unknowns.
            pos_detail = components.pop() if len(components) in (2, 6) else ""
            if len(components) == 5:
                word, headword, katakana_reading, part_of_speech, inflection = components
            elif len(components) == 1:
                # unknown to mecab, gave the same word back
                word = headword = katakana_reading = components[0]
                part_of_speech, inflection = None, None
            else:
                raise MecabProcessError("MeCab returned an unexpected token format.")

            if is_kana_str(word) or to_katakana(word) == to_katakana(katakana_reading):
                katakana_reading = None

            yield MecabParsedToken(
                word=word,
                headword=headword,
                katakana_reading=(katakana_reading or None),
                part_of_speech=PartOfSpeech(part_of_speech or None),
                inflection_type=Inflection(inflection or None),
                pos_detail=pos_detail,
            )

    def reading(self, expr: str) -> str:
        """Formats furigana using Anki syntax, e.g. 野獣[やじゅう]の 様[よう]な 男[おとこ]."""
        buf = io.StringIO()
        for out in self.translate(expr):
            if out.katakana_reading and to_katakana(out.katakana_reading) != to_katakana(out.word):
                buf.write(format_output(out.word, to_hiragana(out.katakana_reading)))
            else:
                buf.write(out.word)
        return buf.getvalue()


def main() -> None:
    mecab = MecabController()

    try_expressions = (
        "カリン、自分でまいた種は自分で刈り取れ",
        "昨日、林檎を2個買った。",
        "真莉、大好きだよん＾＾",
        "彼２０００万も使った。",
        "彼二千三百六十円も使った。",
        "千葉",
        "昨日すき焼きを食べました",
        "二人の美人",
        "詳細はお気軽にお問い合わせ下さい。",
        "Lorem ipsum dolor sit amet. ",
        "Съешь ещё этих мягких французских булок, да выпей же чаю.",
        "粗末な家に住んでいる",
        "向けていた目",
        "軽そうに見える",
        "相合い傘",
        "放っておけない",
        "放っておいて",
        "有り難う",
        "プールから出て",
        "一人暮らし",
        "今日は",
        "いい気分に当たって",
        "助からない。",
        "乗り込え",
        "ほほ笑む",
        "歩いた",
        "荒んだ",
        "温玉",
        "他人のアソコ弄ってる",
        "拗らせる,拗らせちゃった",
        "打付ける,打付けた",
        "遣る方無い",
        "死んだよ",
    )
    for idx, expr in enumerate(try_expressions):
        print(f"expr  #{idx:02d}: {mecab.reading(expr)}")
        for jdx, token in enumerate(mecab.translate(expr)):
            print(f"token #{jdx:02d}: {token}")
        print("." * 20)


if __name__ == "__main__":
    main()
