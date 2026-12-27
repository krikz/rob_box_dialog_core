"""Заказ, который собирает сам ход, без модели (ADR-0148; rob_box_project#5542, #3609).

«Робот, спой хором инспектор гаджет» (живой ход 23.12.2026 19:28:08Z): форма хода закрыла выступление и потребовала
``request_music``, а модель дважды подряд прислала ``perform`` со своим стишком. Повторы кончились, робот сказал «Не
понял, как это сделать», песня не заказана. Название стоит в самой реплике, выбирать модели нечего.

То же с пьесой, которую хост нашёл по имени («сыграй калинку», ``knowledge.PLAY_ROUTE``): живой ход 23.12.2026
20:18:11Z длился 3,4 с, из них около двух модель переписывала название в аргумент ``request_music``.

То же с просьбой играть дальше вживую или готовыми записями («дальше вживую», «верни готовые»,
``knowledge.RENDER_ROUTE``, #6949): режим назван в самой реплике. И с просьбой включить следующий трек сета
(``knowledge.NEXT_ROUTE``, #6949): живой ход 26.12 — модель сказала «Переключаюсь.» и не позвала ничего.

И с криком зверя («изобрази слона», «порычи аллигатором», ``knowledge.creature_form``, #5542): зверь назван, ответ хода -
сам крик, слов рядом с ним не бывает.

Какой тул и с чем звать, говорит форма пути пения (``knowledge.SingForm.code_args``). Реплика, где рядом с песней
просят ещё что-то («спой хором нирвану и включи мигалку»), идёт модели: один тул её не исполнит.
"""

from __future__ import annotations

from typing import FrozenSet, Optional

from rob_box_dialog import knowledge as kn
from rob_box_dialog.agents import agent_spec, tools_for
from rob_box_dialog.beatbox_ask import more_than_beatbox
from rob_box_dialog.choir_ask import CHOIR_WISH_WORDS, choir_name, choir_new, choir_story, choir_topic
from rob_box_dialog.command import Command, Form, ToolCall
from rob_box_dialog.second_ask import asks_beside
from rob_box_dialog.session import SessionSnapshot
from rob_box_dialog.sung_piece import sung_piece
from rob_box_dialog.tools_view import motion_named, requested_groups

#: Группа тулов, слова которой заказ песни исполняет сам: «спой», «песню», «музыку».
ORDER_GROUPS: FrozenSet[str] = frozenset({"music"})
#: Группы тулов, слова которых крик зверя исполняет сам: «изобрази», «покажи», «включи звук», «голосом».
CRY_GROUPS: FrozenSet[str] = frozenset({"animation", "sound", "voice"})
#: Глагол просьбы внутри названия — вторая просьба: «нирвану и включи мигалку». Слова нужды и «давай» — не она:
#: «я хочу быть с тобой», «давай за жизнь» — названия.
SECOND_ASK_VERBS: FrozenSet[str] = (
    frozenset((*kn.BEATBOX_ASK_VERBS, *kn.SPEECH_ASK_VERBS, *kn.CREATURE_SPEAK_VERBS))
    - frozenset((*CHOIR_WISH_WORDS, "давай", "давайте")))


def code_order(form: Form, snapshot: SessionSnapshot) -> Optional[Command]:
    """Команда хода, собранная кодом; ``None`` — ход идёт модели: форма такого заказа не знает, тула у агента нет
    или в реплике есть и другая просьба (:func:`asks_more`). Форма без поля для слов человека (``code_text``)
    такой просьбы не пропустит сама: хост отдаёт её путь, только когда разобрал реплику целиком («вернись к
    готовым» - не поездка)."""
    sing = form.sing_form
    if sing is None or sing.code_args is None:
        return None
    more = more_than_cry if sing.needs_tool == kn.CHIMERA_TOOL else asks_more
    if sing.code_text and more(form.text):
        return None
    if sing.needs_tool not in tools_for(agent_spec(snapshot.agent), snapshot.owners):
        return None
    said = {sing.code_text: form.text} if sing.code_text else {}
    return Command(actions=(ToolCall(sing.needs_tool, {**dict(sing.code_args), **said}),))


def more_than_cry(text: str) -> bool:
    """Рядом с криком зверя просят ещё что-то: «изобрази слона и поезжай на кухню», «изобрази птицу и расскажи
    анекдот», «изобрази слона погромче»."""
    names = tuple(form for forms in kn.CREATURE_FORMS.values() for form in forms)
    loudness = "volume" in requested_groups(text)
    return loudness or motion_named(text) or asks_beside(text, names, CRY_GROUPS)


def asks_more(text: str) -> bool:
    """Рядом с песней просят ещё что-то: слова другой группы тулов («…погромче»), движение («…и поезжай на кухню»),
    второй глагол просьбы в названии («…и расскажи анекдот»). «Сыграй калинку и спой её» - одна просьба об одной вещи
    (:mod:`.sung_piece`, #4014): судят слова о ней без «и спой». Тема новой песни хора просьбой не бывает: «придумай
    и спой песню хором, а мы пойдём отмечать», «сочини песню про твой голос…» (#5542). У битбокса названия нет, и его
    глагол просьбы — не вторая просьба: о нём судит :func:`.beatbox_ask.more_than_beatbox`."""
    if kn.beatbox_asked(text):
        return more_than_beatbox(text)
    piece = sung_piece(text)
    asked = text if piece is None else piece.order
    topic = choir_new(asked) or ""
    if choir_story(topic):
        return False
    if motion_named(asked) or (set(requested_groups(asked)) - ORDER_GROUPS and not choir_topic(topic)):
        return True
    return bool(set(choir_name(asked).split()) & SECOND_ASK_VERBS)
