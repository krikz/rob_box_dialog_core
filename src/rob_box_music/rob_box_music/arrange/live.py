"""Живая форма одной темы (rob_box_project#6949 Ж2): тема живёт 5–8 минут, как у диджея-лайвкодера.

Слово владельца 22.12: «хотел бы, чтобы робот мог лайвкодить как диджей» — и запись, где одна тема звучала 5 минут
(проходы середины формы без повторных интро и аутро), ему понравилась. Клубная форма трека — 32–64 такта (1–2 мин);
живая — та же форма, а её середина (всё между ``intro*`` и ``outro*``) повторена проходами:
``intro… | build drop break drop2 | build~2 drop~2 break~2 drop2~2 | … | outro…``. Проход ``k`` — те же секции с
меткой ``knowledge.PASS_MARK`` (вид секции, слои и LPF стиля — от имени без метки, ``knowledge.section_base``), так что
хук развивается, тема звучит, а гармония складывается в каждом проходе, как в первом. Смены рисунков по фразам —
вариации трека (``compose(variation=k)``, Ж1), их ставит плеер на ходу (Ж3).

Интро и аутро живой формы — по 16 тактов (:data:`LIVE_EDGE_BARS`): сведение двух тем сета — 16 тактов (вход с
фильтром, своп баса и бочки на 8-м такте, уходящая гаснет фильтром хвоста), а не 8 (:func:`live_transition`).

Длина формы остаётся кратной ``knowledge.FORM_BARS_STEP`` (период ударных): проход, середина которого не кратна шагу,
дотягивается последней секцией прохода (у ``long64`` — ``break2`` и ``break2~k`` 4 → 8 тактов). Проходов — сколько ближе к
заказанной длине ``live_s`` секунд при темпе трека, но не длиннее ``knowledge.LIVE_MAX_BARS``.
"""

from __future__ import annotations

from typing import Tuple

from dataclasses import replace

from .. import knowledge as kn
from ..model import BEATS_PER_BAR, Transition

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


#: Интро и аутро живой формы — по столько тактов: сведение тем в живом сете 16 тактов вместо 8 (#6949, как у
#: диджея: вход с фильтром снизу, своп баса и бочки на середине, уходящая гаснет фильтром), см. :func:`live_transition`.
LIVE_EDGE_BARS = 16


def _edge(block: FormSpec) -> FormSpec:
    """Край формы (``intro…`` или ``outro…``) ровно на :data:`LIVE_EDGE_BARS` тактов: поровну на секции края,
    кратно 4 (у всех стилей край — две секции: 8 + 8, граница — такт свопа баса)."""
    share = LIVE_EDGE_BARS // len(block) // 4 * 4
    bars = [share] * len(block)
    bars[-1] += LIVE_EDGE_BARS - sum(bars)
    return tuple((name, n, energy, roles) for (name, _b, energy, roles), n in zip(block, bars))


def live_transition(transition: Transition) -> Transition:
    """Сведение живой формы: фраза :data:`LIVE_EDGE_BARS`, своп баса — на границе секций края (середина)."""
    return replace(transition, phrase_bars=LIVE_EDGE_BARS, bass_swap_bar=LIVE_EDGE_BARS // 2)


def _unit_bars(spec: FormSpec) -> int:
    """Тактов в повторном проходе середины: середина, дотянутая до шага ударных; середины нет — 0."""
    lo, hi = _middle(spec)
    bars = sum(b for _n, b, _e, _r in spec[lo:hi])
    return bars + (-bars) % kn.FORM_BARS_STEP if bars else 0


def live_passes(spec: FormSpec, bpm: float, live_s: float) -> int:
    """Проходов середины формы ``spec``, чтобы трек при ``bpm`` звучал ближе всего к ``live_s`` секундам (не длиннее
    ``knowledge.LIVE_MAX_BARS``), но не меньше двух: у каждого трека живого сета — живая форма, иначе соседние темы
    не сведутся (сведение — по краям формы). ``live_s`` ≤ 0 или середины нет — 1 (форма как есть)."""
    unit = _unit_bars(spec)
    if live_s <= 0 or not unit:
        return 1
    edges = 2 * LIVE_EDGE_BARS
    target = live_s * bpm / (60.0 * BEATS_PER_BAR)
    passes = int(round((target - edges) / unit))
    return max(2, min(passes, (kn.LIVE_MAX_BARS - edges) // unit))


def live_form(spec: FormSpec, bpm: float, live_s: float) -> FormSpec:
    """Форма ``spec`` с серединой, повторённой :func:`live_passes` раз: ``intro…`` (:data:`LIVE_EDGE_BARS` тактов),
    середина, проходы ``2…n`` с меткой ``knowledge.PASS_MARK``, ``outro…`` (:data:`LIVE_EDGE_BARS`). Каждый проход
    кратен шагу ударных (последняя секция прохода дотянута: у ``long64`` 44 → 48), значит, и вся форма. Один проход —
    ``spec`` как есть."""
    passes = live_passes(spec, bpm, live_s)
    if passes == 1:
        return spec
    lo, hi = _middle(spec)
    pad = _unit_bars(spec) - sum(b for _n, b, _e, _r in spec[lo:hi])
    passes_spec = []
    for k in range(1, passes + 1):
        mark = "" if k == 1 else f"{kn.PASS_MARK}{k}"
        unit = [(f"{name}{mark}", bars, energy, roles) for name, bars, energy, roles in spec[lo:hi]]
        name, bars, energy, roles = unit[-1]
        unit[-1] = (name, bars + pad, energy, roles)  # проход — кратный шагу ударных
        passes_spec += unit
    return (*_edge(spec[:lo]), *passes_spec, *_edge(spec[hi:]))


__all__ = ["LIVE_EDGE_BARS", "live_form", "live_passes", "live_transition"]
