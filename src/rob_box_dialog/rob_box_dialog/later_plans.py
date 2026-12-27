"""Что запланировано на потом - глазами хода диалога (ADR-0182): раздел снимка, тул дел в срезе и слова после «стоп».

Список держит владелец тула, хост отдаёт его портом ``planned`` (``later.Planned``). Без него диалог о плане не знал: на «хватит,
больше не объезжай, отмени» робот остановил поездку и через десять минут поехал снова (сухой стенд 27.12.2026).
"""

from __future__ import annotations

from typing import Any, List, Sequence, Tuple

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.agents import agent_spec, tools_for
from rob_box_dialog.when import names_time
from rob_box_dialog.words import has_word

#: Раздел снимка хода: дела так, как их называют вслух.
SECTION = "planned"


def known(ports: Any) -> Tuple[Any, ...]:
    """Дела на потом; порта у хоста нет - пусто."""
    ask = getattr(ports, "planned", None)
    return tuple(ask() or ()) if callable(ask) else ()


def titles(ports: Any) -> List[str]:
    return [deed.title for deed in known(ports)]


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
        if not cancels(text):
            return offered
        names = names[:kn.TOOLS_VISIBLE_MAX - 1]
    return tuple(get_tool(name) for name in (*names, kn.LATER_TOOL))


def cancels(text: str) -> bool:
    """Слова об отмене: «отмени», «больше не надо», «перестань»."""
    return has_word(text or "", kn.LATER_CANCEL_STEMS)


def forgotten(text: str, cmd: Any) -> bool:
    """«Съезди в холл, а через час напомни мне про врача» - поездка в команде есть, а дела нет. Модель спросила или сама велит
    молчать - не забыла."""
    if cmd.ask is not None or cmd.passed or any(call.tool == kn.LATER_TOOL for call in cmd.actions):
        return False
    return has_word(text or "", kn.LATER_MUST_STEMS) and names_time(text)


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


__all__ = ["SECTION", "cancels", "forgotten", "goes_on", "known", "retells", "titles", "with_tool"]
