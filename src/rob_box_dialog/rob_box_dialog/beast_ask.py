"""Просьба спеть мелодию голосом зверя (rob_box_project#5542): кто поёт и что.

Слово Шифу 26.12.2026: «химера умеет животными звуками работать, а мы это не используем; я попросил пропеть мелодию
аллигатором, но он этого не умеет». Крик зверя («порычи аллигатором», «как говорит слон») — прежняя семья ``creature``:
готовый звук поставки. Здесь — глагол пения и зверь-исполнитель: мелодию ведёт он, хор подпевает
(``rob_box_music.arrange.creatures``). Поэтому такая просьба — семья ``choir``: ноты по названию ищет хор.

Решают слова человека, по таблицам (ADR-0148). Распознаватель пишет «спой аллигаторам» вместо «аллигатором» — сразу за
глаголом пения это одно и то же.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import FrozenSet, List, Mapping, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import name_tokens, without_forms

#: Все звери сразу: птица ведёт, тюлень вторит, бас у аллигатора.
ALL_BEASTS = "звери"
#: Кто поёт → его имя в движке голоса (``rob_box_music.arrange.creatures.CREATURES`` и ``ZOO``).
BEAST_SINGERS: Mapping[str, str] = MappingProxyType({
    "птица": "songbird", "тюлень": "seal", "аллигатор": "alligator", "слон": "elephant", ALL_BEASTS: "zoo"})
#: Глаголы, которыми просят мелодию, а не крик.
BEAST_SING_VERBS: FrozenSet[str] = frozenset((
    "спой", "спойте", "спей", "спеть", "спел", "спела", "споешь", "пой", "пойте", "петь", "запой", "запойте", "напой",
    "напойте", "пропой", "пропойте", "пропеть", "исполни", "исполните", "исполнить", "затяни", "насвисти", "просвисти",
    "сыграй", "сыграйте", "сыграть", "протруби", "прорычи", "прощебечи"))
#: Крик, а не мелодия, если рядом нет слова о ней: «прорычи аллигатором» — крик, «прорычи калинку» — мелодия.
BEAST_CRY_VERBS: FrozenSet[str] = frozenset(("протруби", "прорычи", "прощебечи"))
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


def beast_singer(text: str) -> str:
    """Кто должен петь мелодию: ключ :data:`BEAST_SINGERS` или пусто — зверя не просят или просят крик.

    Зверь — исполнитель: в творительном падеже («спой калинку птичкой»), «голосом аллигатора», «как слон», или так его
    услышал распознаватель (:data:`BEAST_HEARD_AS`). Песня про зверя («спой про слона», «спой птичку»), отказ и вопрос —
    не просьба. Названы двое — поют все."""
    tokens = name_tokens(text or "")
    if set(tokens) & set(kn.BEATBOX_REFUSALS) or _asks_about(tokens):
        return ""
    named = _performers(tokens)
    everyone = without_forms(text or "", BEAST_CHOIR_FORMS)[1]
    if not named and not everyone:
        return ""
    if not _sung(tokens, everyone):
        return ""
    return ALL_BEASTS if everyone or len(set(named)) > 1 else named[0]


def without_beast(text: str) -> str:
    """Реплика без слов о звере: «спой калинку голосом аллигатора» → «спой калинку». Зверя не просят — как есть."""
    if not beast_singer(text):
        return text
    return " ".join(without_forms(text, _forms())[0].split())


def _forms() -> Tuple[str, ...]:
    """Все способы назвать исполнителя, длинные раньше коротких."""
    words = [form for forms in kn.CREATURE_FORMS.values() for form in forms]
    led = [f"{lead} {word}" for lead in kn.CREATURE_VOICE_LEADS for word in words]
    alone = [word for word in words if word.endswith(kn.CREATURE_PERFORMER_ENDINGS)]
    return (*BEAST_CHOIR_FORMS, *led, *alone, *BEAST_HEARD_AS)


def _performers(tokens: Sequence[str]) -> List[str]:
    """Звери, которых просят петь, по порядку."""
    out: List[str] = []
    for spot, token in enumerate(tokens):
        before = tokens[spot - 1] if spot else ""
        if token in BEAST_HEARD_AS and before in BEAST_SING_VERBS:
            out.append(BEAST_HEARD_AS[token])
            continue
        beast = next((name for name, forms in kn.CREATURE_FORMS.items() if token in forms), "")
        if not beast or before in kn.CREATURE_NOT_ASKED_AFTER or before in kn.CREATURE_PREDICATE_VERBS:
            continue
        if token.endswith(kn.CREATURE_PERFORMER_ENDINGS) or before in kn.CREATURE_VOICE_LEADS:
            out.append(beast)
    return out


def _sung(tokens: Sequence[str], everyone: bool) -> bool:
    """Просят спеть: глагол пения, а глагол крика — только с мелодией рядом; или короткая реплика хора зверей."""
    verbs = set(tokens) & BEAST_SING_VERBS
    if verbs - BEAST_CRY_VERBS:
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


__all__ = ["ALL_BEASTS", "BEAST_CHOIR_FORMS", "BEAST_SINGERS", "BEAST_SING_VERBS", "beast_singer", "without_beast"]
