"""Живая форма одной темы (rob_box_project#6949 Ж2): тема живёт 5–8 минут, как у диджея-лайвкодера.

Слово владельца 22.12: «хотел бы, чтобы робот мог лайвкодить как диджей» — и запись, где одна тема звучала 5 минут
(проходы середины формы без повторных интро и аутро), ему понравилась. Клубная форма трека — 32–64 такта (1–2 мин);
живая — та же форма, а её середина (всё между ``intro*`` и ``outro*``) повторена проходами:
``intro… | build drop break drop2 | build~2 drop~2 break~2 drop2~2 | … | outro…``. Проход ``k`` — те же секции с
меткой ``knowledge.PASS_MARK`` (вид секции, слои и LPF стиля — от имени без метки, ``knowledge.section_base``), так что
хук развивается, тема звучит, а гармония складывается в каждом проходе, как в первом. Смены рисунков по фразам —
вариации трека (``compose(variation=k)``, Ж1), их ставит плеер на ходу (Ж3).

Длина формы остаётся кратной ``knowledge.FORM_BARS_STEP`` (период ударных): проход, середина которого не кратна шагу,
дотягивается последней секцией прохода (у ``long64`` — ``break2~k`` 4 → 8 тактов). Проходов — сколько ближе к
заказанной длине ``live_s`` секунд при темпе трека, но не длиннее ``knowledge.LIVE_MAX_BARS``.
"""

from __future__ import annotations

from typing import Tuple

from .. import knowledge as kn
from ..model import BEATS_PER_BAR

FormSpec = kn.FormSpec


def _middle(spec: FormSpec) -> Tuple[int, int]:
    """Границы середины формы: первая секция после ``intro*`` и первая из хвоста ``outro*``."""
    lo = 0
    while lo < len(spec) and spec[lo][0].startswith("intro"):
        lo += 1
    hi = len(spec)
    while hi > lo and spec[hi - 1][0].startswith("outro"):
        hi -= 1
    return lo, hi


def _unit_bars(spec: FormSpec) -> int:
    """Тактов в повторном проходе середины: середина, дотянутая до шага ударных; середины нет — 0."""
    lo, hi = _middle(spec)
    bars = sum(b for _n, b, _e, _r in spec[lo:hi])
    return bars + (-bars) % kn.FORM_BARS_STEP if bars else 0


def live_passes(spec: FormSpec, bpm: float, live_s: float) -> int:
    """Проходов середины формы ``spec``, чтобы трек при ``bpm`` звучал ближе всего к ``live_s`` секундам (не длиннее
    ``knowledge.LIVE_MAX_BARS``). ``live_s`` ≤ 0 или середины нет — 1 (форма как есть)."""
    unit = _unit_bars(spec)
    if live_s <= 0 or not unit:
        return 1
    base = sum(b for _n, b, _e, _r in spec)
    target = live_s * bpm / (60.0 * BEATS_PER_BAR)
    extra = max(0, int(round((target - base) / unit)))
    return 1 + min(extra, max(0, (kn.LIVE_MAX_BARS - base) // unit))


def live_form(spec: FormSpec, bpm: float, live_s: float) -> FormSpec:
    """Форма ``spec`` с серединой, повторённой :func:`live_passes` раз: ``intro…``, середина, проходы ``2…n`` с меткой
    ``knowledge.PASS_MARK`` (последняя секция прохода дотянута до шага ударных), ``outro…``. Один проход — ``spec``."""
    passes = live_passes(spec, bpm, live_s)
    if passes == 1:
        return spec
    lo, hi = _middle(spec)
    middle = spec[lo:hi]
    pad = _unit_bars(spec) - sum(b for _n, b, _e, _r in middle)
    repeats = []
    for k in range(2, passes + 1):
        unit = [(f"{name}{kn.PASS_MARK}{k}", bars, energy, roles) for name, bars, energy, roles in middle]
        name, bars, energy, roles = unit[-1]
        unit[-1] = (name, bars + pad, energy, roles)
        repeats += unit
    return (*spec[:lo], *middle, *repeats, *spec[hi:])


__all__ = ["live_form", "live_passes"]
