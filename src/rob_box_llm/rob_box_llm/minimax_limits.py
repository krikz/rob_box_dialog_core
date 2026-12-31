"""Отказы MiniMax, общие для мозга, слуха и голоса: подписка у них одна."""

from __future__ import annotations

import re

#: Лимит ЧАСТОТЫ подписки: «M Plan rate limit reached: please lower your request rate and concurrency and retry»
#: (platform.minimax.io/docs/api-reference/errorcode). Слова те же, что у кончившейся подписки (2056): «Token Plan rate limit
#: reached: Upgrade your Token Plan…», - но подписка цела и отпускает за минуту. 31.12.2026 так ответили 56 сценам сухого
#: объезда робота, пущенным разом, а ядро хоронило модель на пять минут, как пустой счёт.
_PLAN_RATE_LIMIT = re.compile(r"\bplan rate limit\b|\b2062\b", re.IGNORECASE)


def is_plan_rate_limit(text: str | None) -> bool:
    """Спрашивали слишком часто - деньги есть: повторить чуть позже, провайдера надолго не выключать."""
    return bool(text) and _PLAN_RATE_LIMIT.search(text) is not None
