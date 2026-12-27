"""«Забудь»: человек велит стереть записанное о нём (rob_box_project#7152).

Стирает тул ``knowledge.MEMORY_FORGET_TOOL``: только записи того, кто говорит; «всё» - после «да, забудь»
(``knowledge.TOOL_QUESTIONS``). Здесь - чистые правила по словам реплики:

* :func:`about_person` - стереть просят человека («забудь всё, что ты обо мне знаешь»), а не разговор: такая реплика не
  «новая сессия», хотя «забудь всё» в ней есть. До 0.7.332 робот отвечал на неё «Ок, забыл всё!», чистил разговор, а
  записи о человеке оставались;
* :func:`due` - велит прямо («забудь, что я люблю чай»): команда без тула стирания - не ответ
  (``command._check_forget_due``), иначе модель говорит «забыл», ничего не стерев;
* :func:`meant` - «забудь» сказано о себе («я не инженер, забудь это»): тул в срезе, а звать ли его, решает модель.

«Не забудь» - просьба запомнить, «ладно, забудь» без предмета и «забудь, что я сказал» - о разговоре, не о памяти.
"""

from __future__ import annotations

from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import has_form, has_word, name_tokens


def _said(text: str) -> str:
    return " ".join(name_tokens(text))


def _ordered(said: str) -> bool:
    """В реплике есть «забудь», «сотри», «удали» - и не «не забудь»."""
    return has_word(said, kn.FORGET_ORDER_STEMS) and not has_form(said, kn.FORGET_REMEMBER_FORMS)


def about_person(text: str) -> bool:
    """Стереть просят то, что робот знает о самом человеке: «забудь всё обо мне», «сотри всё, что знаешь про меня»."""
    said = _said(text)
    return _ordered(said) and has_form(said, kn.FORGET_SELF_FORMS)


def due(text: str) -> bool:
    """Велят стереть записанное о человеке: о нём целиком (:func:`about_person`) или один факт («забудь, что я люблю
    чай», «забудь про мою аллергию»). «Забудь, что я говорил» - о разговоре: решает модель."""
    said = _said(text)
    if about_person(text):
        return True
    return (_ordered(said) and has_word(said, kn.FORGET_FACT_STEMS) and has_form(said, kn.FORGET_FACT_FORMS)
            and not has_word(said, kn.FORGET_TALK_STEMS))


def meant(text: str) -> bool:
    """Речь о том, чтобы стереть записанное: «я не инженер, забудь это», «забудь про собаку», «сотри из памяти». Тулу
    место в срезе (``tools_view.requested_groups``); «ладно, забудь» - ни о чём, «не забудь» - просьба запомнить."""
    said = _said(text)
    if has_form(said, kn.FORGET_REMEMBER_FORMS):
        return False
    return (due(text) or (has_word(said, kn.FORGET_MEANT_STEMS) and has_form(said, kn.FORGET_ME_FORMS))
            or (has_word(said, kn.FORGET_ERASE_STEMS) and has_form(said, kn.FORGET_FROM_FORMS)))


__all__ = ["about_person", "due", "meant"]
