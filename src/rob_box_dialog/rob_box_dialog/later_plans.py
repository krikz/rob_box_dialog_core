"""Что запланировано на потом - глазами хода диалога (ADR-0182): раздел снимка, тул дел в срезе и слова после «стоп».

Список держит владелец тула, хост отдаёт его портом ``planned`` (``later.Planned``). Без него диалог о плане не знал: на «хватит,
больше не объезжай, отмени» робот остановил поездку и через десять минут поехал снова (сухой стенд 27.12.2026).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog import later_events, later_pass, later_spoken, phrases
from rob_box_dialog.agents import agent_spec, tools_for
from rob_box_dialog.waypoint_names import same_word, tokens
from rob_box_dialog.when import by_name, names_new_year, names_time
from rob_box_dialog.words import asks_question, has_form, has_word

#: «Хватит ездить»: после «хватит» - чего не делать, а не новая просьба.
_INFINITIVE = ("ть", "ться", "ти", "тись", "чь")
#: Раздел снимка хода: дела так, как их называют вслух.
SECTION = "planned"


def known(ports: Any) -> Tuple[Any, ...]:
    """Дела на потом; порта у хоста нет - пусто."""
    return tuple(deed for deed in _listed(ports) if not deed.done)


def titles(ports: Any) -> List[str]:
    """Раздел снимка: что впереди и что уже сделано при встрече - «ты передал Маше?»."""
    return [deed.title for deed in _listed(ports)]


def _listed(ports: Any) -> Tuple[Any, ...]:
    ask = getattr(ports, "planned", None)
    return tuple(ask() or ()) if callable(ask) else ()


def with_tool(ports: Any, offered: Sequence[Any], snapshot: Any, text: str) -> Sequence[Any]:
    """Срез хода с тулом дел, пока что-то запланировано: отменяют и переносят любыми словами - «всё, хватит», «я передумал»,
    «давай через час». В полном срезе последний тул уступает ему место, только если речь об отмене
    (``knowledge.LATER_CANCEL_STEMS``)."""
    names = [tool.name for tool in offered]
    if not names or kn.LATER_TOOL in names or not known(ports):
        return offered
    if kn.LATER_TOOL not in tools_for(agent_spec(snapshot.agent), snapshot.owners):
        return offered
    if len(names) >= kn.TOOLS_VISIBLE_MAX:
        if not cancels(text) and not forgets(ports, text):
            return offered
        names = names[:kn.TOOLS_VISIBLE_MAX - 1]
    return tuple(get_tool(name) for name in (*names, kn.LATER_TOOL))


def about(ports: Any, rest: str) -> bool:
    """Слова после «хватит» - о том, что запланировано: «объезжать этаж», пока есть дело «буду объезжать этаж», или просто «ездить»,
    пока есть повтор. Служебные слова не в счёт."""
    said, deeds = [word for word in tokens(rest) if len(word) > 3], known(ports)
    if not said or not deeds:
        return False
    if said[0].endswith(_INFINITIVE) and any(deed.again for deed in deeds):
        return True
    planned = [tokens(f"{deed.title} {deed.text}") for deed in deeds]
    return any(all(any(same_word(word, other) for other in words) for word in said) for words in planned)


def cancels(text: str) -> bool:
    """Слова об отмене: «отмени», «больше не надо», «перестань»."""
    return has_word(text or "", kn.LATER_CANCEL_STEMS)


def forgets(ports: Any, text: str) -> bool:
    """Просят забыть условное слово, которое робот помнит: «забудь слово вечеринка». Модель отвечала «Хорошо, забыл» и помнила дальше (4 из
    4, сухой стенд 28.12.2026)."""
    if not has_word(text or "", kn.LATER_FORGET_STEMS):
        return False
    said = tokens(text)
    words = [tokens(later_spoken.shown(deed.title)) for deed in known(ports)]
    return any(word and all(any(same_word(one, other) for other in said) for one in word) for word in words)


def owed(text: str, cmd: Any, planned: bool = False, wake_words: Optional[Sequence[str]] = None, forgotten: bool = False) -> str:
    """Дело на потом просили, а в команде его нет - причина повтора: «съезди в холл, а через час напомни мне про врача» - одна
    поездка; «в новый год поздравь всех» - поздравляет сразу; «таймер отменил» - одними словами. ``planned`` - запланировано ли
    что-нибудь, ``forgotten`` - просят забыть условное слово. Модель спросила или сама велит молчать - не забыла: пусто."""
    said = text or ""
    asks = cmd.ask is not None and not later_spoken.order(said)[0]  # слово и просьба названы - спрашивать не о чем
    if asks or cmd.passed or any(call.tool == kn.LATER_TOOL for call in cmd.actions):
        return ""
    if forgotten:
        return kn.VIOLATION_LATER_NOT_CANCELLED
    if _only_claims(cmd.speech or "", planned):
        return kn.VIOLATION_LATER_NOT_CANCELLED if planned else kn.VIOLATION_LATER_FORGOTTEN
    if names_new_year(said) and has_word(said, kn.LATER_NEW_YEAR_STEMS):
        return kn.VIOLATION_LATER_NOT_NOW
    return kn.VIOLATION_LATER_FORGOTTEN if _not_for_now(said, wake_words) or _only_promises(said, cmd) else ""


def by_code(reason: str, text: str) -> Dict[str, str]:
    """Условное слово, о котором модель и со второго раза только говорит («Хорошо, буду лаять, когда скажете „фас“» - 2 ответа из 4, сухой стенд
    28.12.2026), ставит и снимает код: аргументы тула. Так же - слова, которые обещано передать. О другом - пусто: команда модели идёт как
    есть."""
    if reason == kn.VIOLATION_LATER_NOT_CANCELLED:
        return {"do": "cancel", "what": text}
    when, what = later_spoken.order(text) if reason == kn.VIOLATION_LATER_FORGOTTEN else ("", "")
    if what:
        return {"do": "act", "when": when, "what": what}
    words, when = later_pass.passed(text).words, "" if names_time(text) else later_pass.condition(text)
    return {"do": "remind", "when": when, "what": words} if reason == kn.VIOLATION_LATER_FORGOTTEN and words and when else {}


def _not_for_now(said: str, wake_words: Optional[Sequence[str]]) -> bool:
    """Без тула не сбудется: «через час напомни», «когда придёт Маша, скажи ей…»."""
    timed = has_word(said, kn.LATER_MUST_STEMS) and (names_time(said) or by_name(said) != said)
    return timed or later_events.waits(said) and not asks_question(later_events.without(said), wake_words)


def _only_promises(said: str, cmd: Any) -> bool:
    """«Передай Маше…» - «Хорошо, передам», а тула в команде нет: не передаст."""
    return not cmd.actions and has_form(cmd.speech or "", kn.LATER_PASS_CLAIMS) and bool(later_pass.whom(said))


def _only_claims(speech: str, planned: bool) -> bool:
    """Модель говорит «таймер отменил», а он идёт, или «таймер поставил», а его нет."""
    claims = kn.LATER_OFF_CLAIMS if planned else kn.LATER_PUT_CLAIMS
    return has_form(speech, claims) and has_word(speech, kn.LATER_CLAIMED_STEMS)


def retells(speech: Any) -> bool:
    """Модель говорит о деле, о котором только что сказал тул: «Таймер на пять минут поставил.» - «Ставлю таймер и еду в
    столовую.»"""
    return cancels(speech) or has_word(speech or "", kn.LATER_STEMS)


def goes_on(ports: Any, chain_run: Any) -> str:
    """Стоп посреди повторяющейся просьбы её не отменяет: «каждые десять минут объезжай этаж», «стой» - и через десять минут робот
    поехал бы снова, будто его не слышали. Об этом он говорит сразу, в итоге вереницы (``turn.close_chain``). Отменяли той же
    фразой - об исходе отмены скажет тул."""
    turn = chain_run.turn
    if chain_run.stop_epoch is None or turn.source != kn.LATER_SOURCE or cancels(chain_run.stopped_by):
        return ""
    again = next((deed.again for deed in known(ports) if deed.again and deed.text == turn.text), "")
    return phrases.text("later.goes_on", when=again) if again else ""


__all__ = ["SECTION", "about", "by_code", "cancels", "forgets", "goes_on", "known", "owed", "retells", "titles", "with_tool"]
