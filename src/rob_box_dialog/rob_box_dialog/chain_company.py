"""Сопровождение вереницы (ADR-0165 §9.5): чем робот занимает паузу, пока едет или делает дело за делом.

Слово владельца 05.11.2026 (Telegram, 09:17Z): «пока вереница идёт, робот не молчит — коротко комментирует по ходу и
показывает анимации», и В8: «прикинуть, чтоб не было неловкой паузы». Правило — по времени тишины, а не по числу шагов:
быстрые шаги копятся и звучат одной фразой, на долгой дороге робот изредка говорит, что ещё едет, а между словами
показывает лицо.

Чистый модуль: счёт тишины и выбор. Что сказать, знает ``action_chain`` (``step_news``, ``step_still``); звучит ли робот,
видит ход (``turn.accompany``).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

from rob_box_dialog import knowledge as kn

#: Чем занять паузу (:meth:`Pauses.fill`): новое по ходу вереницы, «ещё еду», лицо паузы.
NEWS, STILL, FACE = "news", "still", "face"


@dataclass(frozen=True)
class Pauses:
    """Счёт пауз вереницы, с: ``quiet`` — робот молчит, ``idle`` — и молчит, и лица паузы не показывает, ``step`` — идёт
    текущий шаг, ``k`` — его номер (``None`` — шаг не идёт: робот на остановке)."""

    quiet: float = 0.0
    idle: float = 0.0
    step: float = 0.0
    k: Optional[int] = None

    def after(self, seconds: float, k: Optional[int], busy: bool) -> "Pauses":
        """Прошло ещё ``seconds``. ``busy`` — паузы нет: робот звучит, играет музыка, с ним говорят. На остановке — тоже:
        там говорит и ждёт ответа она сама."""
        step = self.step + seconds if k == self.k else 0.0
        if busy or k is None:
            return Pauses(step=step, k=k)
        return Pauses(self.quiet + seconds, self.idle + seconds, step, k)

    def fill(self, news: bool, still: bool, start_s: float = 0.0) -> str:
        """Чем занять паузу сейчас: :data:`NEWS`, :data:`STILL`, :data:`FACE` или ``""`` — рано. ``news`` — есть что
        сказать нового, ``still`` — шаг из долгих. О шаге, что отказал бы сразу, говорить рано: новое ждёт ``start_s``
        секунд от его начала."""
        if news and self.quiet >= kn.CHAIN_AWKWARD_PAUSE_S and self.step >= start_s:
            return NEWS
        if still and not news and self.quiet >= kn.CHAIN_COMMENT_EVERY_S:
            return STILL
        return FACE if self.idle >= kn.CHAIN_AWKWARD_PAUSE_S else ""

    def spoke(self) -> "Pauses":
        """Робот заговорил: тишина считается заново."""
        return Pauses(step=self.step, k=self.k)

    def showed(self) -> "Pauses":
        """Лицо паузы показано: до следующего — пауза после него."""
        return replace(self, idle=-kn.CHAIN_PAUSE_FACE_S)


__all__ = ["FACE", "NEWS", "Pauses", "STILL"]
