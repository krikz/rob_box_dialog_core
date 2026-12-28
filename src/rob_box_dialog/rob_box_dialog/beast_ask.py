"""Просьба спеть мелодию голосом зверя (rob_box_project#5542): кто поёт и что.

Слово Шифу 26.12.2026: «химера умеет животными звуками работать, а мы это не используем; я попросил пропеть мелодию
аллигатором, но он этого не умеет». Крик зверя («порычи аллигатором», «как говорит слон») — прежняя семья ``creature``:
готовый звук поставки. Здесь — глагол пения и зверь-исполнитель: мелодию ведёт он, хор подпевает
(``rob_box_music.arrange.creatures``). Поэтому такая просьба — семья ``choir``: ноты по названию ищет хор.

Зверя просят по-разному: «спой калинку аллигатором», «пусть слон споёт катюшу», «звери, спойте», «спой калинку вместе с
птичкой», «насвисти калинку». Решают слова человека, по таблицам (ADR-0148). Распознаватель пишет «спой аллигаторам»
вместо «аллигатором» — сразу за глаголом пения это одно и то же.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import FrozenSet, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.rap_ask import RAP_WORDS
from rob_box_dialog.words import name_tokens, without_forms

#: Все звери сразу: птица ведёт, тюлень вторит, бас у аллигатора.
ALL_BEASTS = "звери"
#: Кто поёт → его имя в движке голоса (``rob_box_music.arrange.creatures.CREATURES`` и ``ZOO``).
BEAST_SINGERS: Mapping[str, str] = MappingProxyType({
    "птица": "songbird", "тюлень": "seal", "аллигатор": "alligator", "слон": "elephant", ALL_BEASTS: "zoo"})
#: Глаголы, которыми просят петь: за ними и зверь-напарник — «спой калинку с птичкой».
BEAST_VOICE_VERBS: FrozenSet[str] = frozenset((
    "спой", "спойте", "спей", "спеть", "спел", "спела", "споешь", "пой", "пойте", "петь", "запой", "запойте", "напой",
    "напойте", "пропой", "пропойте", "пропеть", "исполни", "исполните", "исполнить", "затяни"))
#: Свист — птица, хотя её и не назвали: «насвисти калинку».
BEAST_WHISTLE_VERBS: FrozenSet[str] = frozenset((
    "насвисти", "насвистите", "насвистывай", "просвисти", "просвистите", "посвисти", "посвистите"))
#: Глагол крика называет зверя сам. Крик это или мелодия, решают слова рядом: «прорычи аллигатором» — крик, «прорычи
#: калинку» — мелодия.
BEAST_CRY_VERBS: Mapping[str, str] = MappingProxyType({
    "протруби": "слон", "прорычи": "аллигатор", "прореви": "тюлень", "провой": "тюлень", "прощебечи": "птица"})
#: Глаголы, которыми просят мелодию, а не крик.
BEAST_SING_VERBS: FrozenSet[str] = (
    BEAST_VOICE_VERBS | BEAST_WHISTLE_VERBS | frozenset(BEAST_CRY_VERBS) | {"сыграй", "сыграйте", "сыграть"})
#: «Пусть слон споёт», «хочу, чтобы крокодил спел»: слово желания и глагол рядом со зверем.
BEAST_WISH_LEADS: FrozenSet[str] = frozenset(("пусть", "пускай", "чтобы", "чтоб"))
BEAST_WISH_VERBS: FrozenSet[str] = frozenset((
    "споет", "споют", "поет", "поют", "спел", "спела", "спели", "пел", "пела", "пели", "запоет", "запоют", "пропоет",
    "пропоют", "исполнит", "исполнят", "просвистит", "протрубит", "прорычит"))
#: Между зверем и этим глаголом — не больше слов: «пусть слон нам споёт».
BEAST_WISH_GAP = 1
#: Зверь сам: в именительном к нему обращаются («аллигатор, спой калинку») или о нём просят («пусть споёт слон»).
BEAST_NAMES: Mapping[str, str] = MappingProxyType({
    "аллигатор": "аллигатор", "крокодил": "аллигатор", "птица": "птица", "птичка": "птица", "тюлень": "тюлень",
    "слон": "слон", "слоник": "слон", "звери": ALL_BEASTS, "зверушки": ALL_BEASTS, "животные": ALL_BEASTS})
#: «В исполнении слона», «в стиле аллигатора»; у прочих слов перед зверем (``CREATURE_VOICE_LEADS``) предлога нет.
BEAST_MANNERS: FrozenSet[str] = frozenset(("исполнении", "стиле", "манере"))
#: «Вместе с птичкой», «дуэтом со слоном»: зверь поёт, хор — с ним.
BEAST_WITH: FrozenSet[str] = frozenset(("с", "со"))
BEAST_TOGETHER: FrozenSet[str] = frozenset(("вместе", "дуэтом", "напару"))
#: Слово, которое распознаватель пишет вместо творительного падежа: звучит оно так же.
BEAST_HEARD_AS: Mapping[str, str] = MappingProxyType({
    "аллигаторам": "аллигатор", "крокодилам": "аллигатор", "слонам": "слон", "слоникам": "слон", "тюленям": "тюлень"})
#: Хор зверей. Длинные формы раньше коротких: уходят целиком.
BEAST_CHOIR_FORMS: Tuple[str, ...] = (
    "голосами всех зверей", "голосами зверей", "голосами животных", "хором всех зверей", "хором зверей",
    "хором животных", "звериным хором", "всеми зверями", "всеми животными", "зверями", "животными", "зверушками",
    "зоопарком")
#: Короткая реплика без глагола («калинку птичкой», «робот, хором зверей») — не длиннее стольких слов.
BEAST_BARE_WORDS_MAX = 4
_BARE_CHOIR = "хор"
#: Определение зверя: «маленькой птичкой», «голосом злого аллигатора» — с ним и уходит.
_ADJECTIVE_ENDINGS: Tuple[str, ...] = ("ой", "ей", "ым", "им", "ого", "его")


class _Performer(NamedTuple):
    """Зверь-исполнитель и слова о нём: от ``first`` до ``last`` не включая; ``also`` — ещё одно слово поодаль."""

    beast: str
    first: int
    last: int
    also: int = -1


def beast_singer(text: str) -> str:
    """Кто должен петь мелодию: ключ :data:`BEAST_SINGERS` или пусто — зверя не просят или просят крик.

    Зверь — исполнитель: в творительном падеже («спой калинку птичкой»), «голосом аллигатора», «как слон», «пусть слон
    споёт», «вместе с птичкой», или его называет глагол («насвисти»). Песня про зверя («спой про слона», «спой
    птичку»), отказ, вопрос и рэп (слов звери не знают) — не просьба. Названы двое — поют все."""
    tokens = name_tokens(text or "")
    if set(tokens) & {*kn.BEATBOX_REFUSALS, *RAP_WORDS} or _asks_about(tokens):
        return ""
    named = [performer.beast for performer in _performers(tokens)]
    everyone = ALL_BEASTS in named or without_forms(text or "", BEAST_CHOIR_FORMS)[1]
    if not named and not everyone:
        return _by_verb(tokens)
    if not _sung(tokens, everyone):
        return ""
    return ALL_BEASTS if everyone or len(set(named)) > 1 else named[0]


def sings_as_usual(text: str) -> bool:
    """Песню просят голосом зверя, который петь не умеет: «спой калинку котом» — песня и будет, обычная. «Спой котом» —
    мяуканье: кроме зверя и глагола, просить нечего."""
    tokens = [token for token in name_tokens(text or "") if token not in kn.MUSIC_ADDRESS_WORDS]
    beasts = {form for forms in kn.CREATURE_FORMS.values() for form in forms}
    named = {*beasts, *BEAST_SING_VERBS, *kn.CREATURE_VOICE_LEADS, *kn.CREATURE_FILLER_WORDS, *kn.CREATURE_GENRES}
    return bool(set(tokens) & BEAST_SING_VERBS) and bool(set(tokens) - named)


def without_beast(text: str) -> str:
    """Реплика без слов о звере: «спой калинку голосом аллигатора» → «спой калинку», «пусть слон споёт катюшу» →
    «катюшу». Зверя не просят — как есть."""
    if not beast_singer(text):
        return text
    tokens = name_tokens(without_forms(text, BEAST_CHOIR_FORMS)[0])
    about = {spot for performer in _performers(tokens)
             for spot in (*range(performer.first, performer.last), performer.also)}
    voice = BEAST_WHISTLE_VERBS | set(BEAST_CRY_VERBS)  # глагол и есть голос зверя: «протруби имперский марш»
    return " ".join(token for spot, token in enumerate(tokens) if spot not in about and token not in voice)


def _performers(tokens: Sequence[str]) -> List[_Performer]:
    """Звери, которых просят петь, по порядку."""
    found = (_invited(tokens, spot) or _playing(tokens, spot) for spot in range(len(tokens)))
    return [performer for performer in found if performer]


def _invited(tokens: Sequence[str], spot: int) -> Optional[_Performer]:
    """Зверя зовут по имени: «аллигатор, спой калинку», «пусть слон споёт», «пусть споёт тюлень»."""
    beast = BEAST_NAMES.get(tokens[spot], "")
    if not beast:
        return None
    if _word(tokens, spot + 1) in BEAST_VOICE_VERBS:
        return _Performer(beast, spot, spot + 1)
    lead = next((at for at in range(spot) if tokens[at] in BEAST_WISH_LEADS), -1)
    near = range(max(0, spot - BEAST_WISH_GAP - 1), min(len(tokens), spot + BEAST_WISH_GAP + 2))
    verb = next((at for at in near if tokens[at] in BEAST_WISH_VERBS), -1)
    if lead < 0 or verb < 0:
        return None
    return _Performer(beast, min(spot, verb), max(spot, verb) + 1, lead)


def _playing(tokens: Sequence[str], spot: int) -> Optional[_Performer]:
    """Зверь — исполнитель в косвенном падеже: «птичкой», «голосом аллигатора», «в исполнении слона», «с тюленем»."""
    token = tokens[spot]
    if token in BEAST_HEARD_AS:
        asked = _word(tokens, spot - 1) in BEAST_SING_VERBS
        return _Performer(BEAST_HEARD_AS[token], spot, spot + 1) if asked else None
    beast = next((name for name in BEAST_SINGERS if token in kn.CREATURE_FORMS.get(name, ())), "")
    first = _first_word(tokens, spot) if beast else -1
    return _Performer(beast, first, spot + 1) if first >= 0 else None


def _first_word(tokens: Sequence[str], spot: int) -> int:
    """С какого слова начинается исполнитель, который стоит на ``spot``: с ним уходят его определение и «голосом»,
    «в исполнении», «вместе с». Зверь — не исполнитель («про слона», «он был слоном») — ``-1``."""
    kind = _word(tokens, spot - 1)
    first = spot - 1 if kind.endswith(_ADJECTIVE_ENDINGS) and kind not in BEAST_SING_VERBS else spot
    before = _word(tokens, first - 1)
    if before in kn.CREATURE_VOICE_LEADS:
        return first - 1
    if before in BEAST_MANNERS:
        return max(0, first - 2)
    if not tokens[spot].endswith(kn.CREATURE_PERFORMER_ENDINGS):
        return -1
    if before in BEAST_WITH and BEAST_VOICE_VERBS & set(tokens[:first]):
        return first - 1 - (_word(tokens, first - 2) in BEAST_TOGETHER)
    theme = before in kn.CREATURE_NOT_ASKED_AFTER or before in kn.CREATURE_PREDICATE_VERBS
    return -1 if theme else first


def _word(tokens: Sequence[str], spot: int) -> str:
    """Слово на месте ``spot``; за краем реплики — пусто."""
    return tokens[spot] if 0 <= spot < len(tokens) else ""


def _by_verb(tokens: Sequence[str]) -> str:
    """Зверя называет глагол: свист — птица; «протруби имперский марш» — слон, а одно «протруби» — крик."""
    if BEAST_WHISTLE_VERBS & set(tokens):
        return "птица"
    cry = next((token for token in tokens if token in BEAST_CRY_VERBS), "")
    said = [token for token in tokens if token != cry and token not in kn.MUSIC_ADDRESS_WORDS]
    return BEAST_CRY_VERBS[cry] if cry and said else ""


def _sung(tokens: Sequence[str], everyone: bool) -> bool:
    """Просят спеть: глагол пения, а глагол крика — только с мелодией рядом; или короткая реплика хора зверей."""
    verbs = set(tokens) & (BEAST_SING_VERBS | BEAST_WISH_VERBS)
    if verbs - set(BEAST_CRY_VERBS):
        return True
    if verbs:
        return len(tokens) > 2 or "мелодию" in tokens
    return everyone and len(tokens) <= BEAST_BARE_WORDS_MAX and any(token.startswith(_BARE_CHOIR) for token in tokens)


def _asks_about(tokens: Sequence[str]) -> bool:
    """Вопрос о звере («как поёт птица»), а не просьба; «какую-нибудь мелодию» — не вопрос. «Как» перед самим зверем —
    сравнение: «спой как птица»."""
    beasts = {form for forms in kn.CREATURE_FORMS.values() for form in forms}
    for spot, token in enumerate(tokens):
        after = tokens[spot + 1] if spot + 1 < len(tokens) else ""
        if token in kn.QUESTION_LEADS and after not in kn.CREATURE_INDEFINITE_TAILS and not (
                token == "как" and after in beasts and spot):
            return True
    return False


__all__ = ["ALL_BEASTS", "BEAST_CHOIR_FORMS", "BEAST_SINGERS", "BEAST_SING_VERBS", "beast_singer", "sings_as_usual",
           "without_beast"]
