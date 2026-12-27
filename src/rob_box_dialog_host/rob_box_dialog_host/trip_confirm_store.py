"""Режим подтверждения поездок (``rob_box_dialog.trip_confirm``) у хоста: один на робота, голос и чаты читают один объект.

Слово владельца 27.12.2026 (Telegram, 06:05Z): «можно ему сказать чтоб не переспрашивал… и можно попросить чтобы всегда с
подтверждением». Сказанное держится, пока не скажут иначе, - и после перезапуска: файл JSON (``{"mode": "always"}``)
рядом с остальным состоянием робота. Файла нет или он битый - режима не называли; записать не вышло - строка в журнал, а
режим действует до перезапуска.
"""

from __future__ import annotations

import json
import os
from typing import Callable

from rob_box_dialog.trip_confirm import ALWAYS, NEVER


class TripConfirmStore:
    """Порт ``trip_confirm``: ``mode`` - режим (``""`` - не называли), ``set`` - поменять. ``path`` пуст - без файла."""

    def __init__(self, path: str = "", log: Callable[[str], None] = lambda line: None) -> None:
        self._path, self._log = path, log
        self._mode = self._read()

    @property
    def mode(self) -> str:
        return self._mode

    def set(self, mode: str) -> None:
        self._mode = mode if mode in (ALWAYS, NEVER) else ""
        if not self._path:
            return
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            fresh = f"{self._path}.tmp"
            with open(fresh, "w", encoding="utf-8") as file:
                json.dump({"mode": self._mode}, file)
            os.replace(fresh, self._path)
        except OSError as problem:
            self._log(f"⚠️ [trip-confirm] режим «{self._mode}» не записан ({problem}): держится до перезапуска")

    def _read(self) -> str:
        try:
            with open(self._path, encoding="utf-8") as file:
                saved = json.load(file)
        except (OSError, ValueError):
            return ""
        mode = saved.get("mode") if isinstance(saved, dict) else ""
        return mode if mode in (ALWAYS, NEVER) else ""


__all__ = ["TripConfirmStore"]
