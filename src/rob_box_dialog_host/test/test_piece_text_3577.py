"""Фраза о пьесе, которую робот поставил (ADR-0157 §2.3; rob_box_project#3577).

Её говорит голос (``knowledge.OUTCOME_OWNER_TEXT``), поэтому она короткая: что играет, чьё и, если названного нет, вместо
чего."""

import pytest

from rob_box_dialog_host.media_phrases import launch_text, piece_text


@pytest.mark.parametrize("played, said", [
    ({"title": "Toccata", "composer": "Бах", "source": "score"}, "Ставлю «Toccata», Бах."),
    ({"title": "Hotel California", "composer": "Eagles", "source": "rtttl"}, "Ставлю «Hotel California», Eagles."),
    ({"title": "Смуглянка", "composer": "", "source": "score"}, "Ставлю «Смуглянка»."),
    # у записи из фильма в поле автора — он же
    ({"title": "Pirates Of The Caribbean", "composer": "Pirates of the Caribbean theme", "source": "rtttl"},
     "Ставлю «Pirates Of The Caribbean»."),
    ({"title": "J.S.Bach", "composer": "J.S.Bach", "source": "score"}, "Ставлю «J.S.Bach»."),
    ({"title": "Brandenburg Concerto", "composer": "Бах", "source": "score", "replacement_for": "токкату баха"},
     "«Токкату баха» не нашёл. Ставлю ближайшее: «Brandenburg Concerto», Бах."),
])
def test_the_piece_is_named_once_and_without_excuses(played, said):
    """Мелодию рингтона робот сам раскладывает на аккорды, бас и ударные: оговорка «мелодией, нот для полной
    аранжировки нет» звучала в каждом третьем заказе и была неправдой."""
    assert piece_text(played) == said


def test_what_is_known_about_the_way_comes_first():
    note = "Живую версию на ситаре готовлю — секунд через 50, а пока своя."
    data = {"source_note": note, "played": {"title": "Калинка", "source": "rtttl"}}
    assert launch_text("Включаю музыку.", data) == f"{note} Ставлю «Калинка»."
