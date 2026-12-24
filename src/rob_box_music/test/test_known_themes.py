"""Известные темы сета и метка темы трека (#3609, #3845): тема — отдельное поле трека, а не хвост тегов заказа."""

from dataclasses import replace

import pytest
from rob_box_music import knowledge as kn
from rob_box_music.known_themes import CACHE, KNOWLEDGE, KnownTheme, covers_all, known_themes, names_known
from rob_box_music.set_image import Asked, SetNames, SetSound, image_prompt, title_work
from rob_box_music.source import (CacheTrack, SourceContext, order_tags, set_cache, source_ask, theme_cache, theme_fit,
                                  theme_tags, theme_title)

SWORDFISH = "Paul Oakenfold — Swordfish"
#: Теги заказа сета в образе: стиль, темп, тональность и звук — имён в них нет.
IMAGE_TAGS = f"{kn.GEN_STYLES['club'].tags}, 130 BPM, A minor, big beat, breaks, early 2000s"
IN_IMAGE = CacheTrack("a", "Swordfish", style_key="club", group="t1", prompt=IMAGE_TAGS, theme=SWORDFISH)
#: Черновик образа: трек заказан с тем же звуком, но без темы — имена ещё не проверены.
DRAFT = replace(IN_IMAGE, id="b", title="RoBBox club set", group="t2", theme="")
#: Заказ до поля темы: метка — в конце тегов.
OLD = CacheTrack("c", "Night", style_key="club", group="t3", prompt=f"{kn.GEN_STYLES['club'].tags}, ночной лаунж")
CLUB = source_ask("клубный сет")


def _track(track_id, theme, **fields):
    return CacheTrack(track_id, "Set", style_key="club", group=track_id, theme=theme, **fields)


def _known(cache, source=CACHE):
    return [(theme.name, theme.tracks) for theme in known_themes(cache) if theme.source == source]


# ── Метка темы: какие треки сет считает своими ───────────────────────────────────────────────────────────────

def test_track_is_found_by_its_theme_not_by_the_order_tags():
    ctx = SourceContext(cache=(IN_IMAGE, DRAFT, OLD))
    tags = theme_tags(SWORDFISH)
    assert theme_fit(tags, IN_IMAGE) == 1.0 and theme_fit(tags, DRAFT) == 0.0
    assert [track.id for track in set_cache(CLUB, ctx, tags)] == ["a"]
    assert [track.id for track in theme_cache(CLUB, ctx, tags)] == ["a"]
    assert {track.id for track in set_cache(CLUB, ctx)} == {"a", "b", "c"}, "без темы подходит любой трек стиля"


def test_another_film_of_the_same_dj_is_another_theme():
    assert theme_fit(theme_tags("Paul Oakenfold — The Matrix"), IN_IMAGE) == 0.0
    assert theme_fit(theme_tags("Swordfish"), IN_IMAGE) == 1.0, "произведение без диджея находит трек по названию"


def test_theme_said_in_other_words_of_the_same_row_finds_the_track():
    assert theme_fit(theme_tags("далёкие звёзды"), _track("s", "космос")) == 1.0


def test_label_in_the_tags_of_an_old_order_still_works():
    assert theme_fit(theme_tags("ночной лаунж"), OLD) == 1.0
    assert set_cache(CLUB, SourceContext(cache=(OLD,)), theme_tags("ночной лаунж")) == [OLD]


# ── Известные темы: слова людей, а не описание звука ─────────────────────────────────────────────────────────

def test_sound_of_the_image_is_not_a_theme():
    assert _known([IN_IMAGE, DRAFT, OLD]) == [(SWORDFISH, 1)]


def test_cache_themes_are_counted_and_the_usual_name_wins():
    cache = [_track("1", "ночной лаунж"), _track("2", "рок-дискотека"), _track("3", "Рок дискотека"),
             _track("4", "рок-дискотека"), _track("5", "чтобы уснуть"), _track("6", "чтобы уснуть")]
    assert _known(cache) == [("рок-дискотека", 3), ("чтобы уснуть", 2), ("ночной лаунж", 1)]


def test_cache_theme_of_a_known_row_is_that_theme():
    cache = [_track("1", "далёкие звёзды"), _track("2", "космос")]
    assert _known(cache) == []
    assert dict(_known(cache, KNOWLEDGE))["космос"] == 2


@pytest.mark.parametrize("track", [_track("1", "лаунж", kind="cover"), _track("2", ""), _track("3", "—")])
def test_only_instrumentals_ordered_for_a_theme_make_one(track):
    assert _known([track]) == []


def test_no_more_cache_themes_than_the_chooser_reads():
    cache = [_track(str(i), f"тема{chr(1072 + i)}ночь") for i in range(kn.KNOWN_THEMES_CACHE_MAX + 2)]
    assert len(_known(cache)) == kn.KNOWN_THEMES_CACHE_MAX


# ── Называет ли человек известную тему ───────────────────────────────────────────────────────────────────────

IMAGE_THEME = KnownTheme(SWORDFISH, theme_tags(SWORDFISH), CACHE, 2)
LOUNGE = KnownTheme("ночной спокойный лаунж", theme_tags("ночной спокойный лаунж"), CACHE, 4)


@pytest.mark.parametrize("said,named", [
    ("paul oakenfold swordfish", True),
    ("Swordfish", True),
    ("Paul Oakenfold — The Matrix", False),
    ("Paul Oakenfold", False),
])
def test_image_theme_is_named_whole_or_by_the_work(said, named):
    assert names_known(IMAGE_THEME, said) is named


@pytest.mark.parametrize("said,named", [("лаунж", True), ("что-нибудь спокойное", True), ("рок", False)])
def test_plain_theme_is_named_by_its_words(said, named):
    assert names_known(LOUNGE, said) is named


def test_covers_all_needs_every_word():
    assert covers_all(LOUNGE, "ночной лаунж") and not covers_all(LOUNGE, "ночной джаз")


# ── Имя артиста: в теме есть, в заказе генератору нет ────────────────────────────────────────────────────────

@pytest.mark.parametrize("title,work", [
    (SWORDFISH, "Swordfish"),
    ("Paul Oakenfold - Live - 2001", "Live - 2001"),
    ("рок-дискотека", "рок-дискотека"),
    ("", ""),
])
def test_title_work(title, work):
    assert title_work(title) == work


def test_title_of_the_names_splits_back():
    names = SetNames("Paul Oakenfold", "Swordfish", "film", (), SetSound(("club",), 130))
    assert names.title == SWORDFISH and title_work(names.title) == names.work


def test_artist_never_reaches_the_generator():
    assert order_tags(SWORDFISH) == "swordfish" and theme_title(SWORDFISH) == "Swordfish"
    assert order_tags("пленников прибывших эскобар") == "пленников прибывших эскобар"
    assert order_tags("далёкий космос") == theme_tags("космос"), "строка таблицы — её тегами"
    assert (theme_tags(""), order_tags(""), theme_title("")) == ("", "", "")


def test_speech_asks_for_the_usual_russian_spelling_of_names():
    names = SetNames("Paul Oakenfold", "Swordfish", "film", (), SetSound(("club",), 130))
    system, _user = image_prompt(names, Asked("ты диджей Пол Окенфолд"), [])
    assert "как их принято писать по-русски" in system
