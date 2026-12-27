"""Погода: узнать запрос и место, найти город и рассказать прогноз. Сеть — подставная."""

from urllib.parse import parse_qs, urlparse

import pytest

from rob_box_core import weather

#: Ответ Open-Meteo для Москвы, 27.12.2026, укороченный до трёх дней.
FORECAST = {
    "current": {"time": "2026-12-27T08:30", "temperature_2m": -1.1, "apparent_temperature": -4.0, "weather_code": 45,
                "wind_speed_10m": 1.0},
    "hourly": {"time": [f"2026-12-{day}T{hour:02d}:00" for day in (27, 28) for hour in range(24)],
               "temperature_2m": [-1.2] * 24 + [-2.3] * 24, "weather_code": [3] * 24 + [71] * 24},
    "daily": {"time": ["2026-12-27", "2026-12-28", "2026-12-29"], "weather_code": [45, 77, 0],
              "temperature_2m_min": [-2.4, -2.3, 0.2], "temperature_2m_max": [-0.8, -1.4, 0.3],
              "precipitation_probability_max": [5, 60, 71], "wind_speed_10m_max": [2.2, 2.3, 2.4],
              "sunrise": ["2026-12-27T08:59", "2026-12-28T08:59", "2026-12-29T08:59"],
              "sunset": ["2026-12-27T16:01", "2026-12-28T16:02", "2026-12-29T16:03"]},
}
PLACES = {
    "Москва": [("Москва", "Айдахо", "США", 25060), ("Москва", "Москва", "Россия", 10381222)],
    "Парижа": [("Парижа", "Аугшдаугавский край", "Латвия", None)],
    "Париж": [("Париж", "Иль-де-Франс", "Франция", 2138551)],
    "Казань": [("Казань", "Татарстан", "Россия", 1104738)],
    "Сочи": [("Сочи", "Краснодарский край", "Россия", 327608), ("Сочимилько", "Мехико", "Мексика", 442178)],
}


class Net:
    """Сеть Open-Meteo: чего просили — списком."""

    def __init__(self):
        self.names, self.forecasts = [], []

    def __call__(self, url):
        query = {key: values[0] for key, values in parse_qs(urlparse(url).query).items()}
        if url.startswith(weather.FORECAST_URL):
            self.forecasts.append(query)
            return FORECAST
        self.names.append(query["name"])
        return {"results": [
            {"name": name, "admin1": region, "country": country, "population": people, "latitude": people or 1, "longitude": 1}
            for name, region, country, people in PLACES.get(query["name"], ())]}


@pytest.mark.parametrize("query, place", [
    ("погода в Москве завтра прогноз", "Москве"),  # так спрашивала модель 27.12.2026
    ("погода Москва сегодня 26 декабря 2026", "Москва"),
    ("погода в Нижнем Новгороде на выходные", "Нижнем Новгороде"),
    ("погода в Ростове-на-Дону", "Ростове-на-Дону"),
    ("какая температура воздуха и погода в Самаре", "Самаре"),
    ("как там погода", ""),
    ("погода на новый год 31 декабря 2026 Москва прогноз", "Москва"),
    ("погода в Новом Уренгое", "Новом Уренгое"),
    ("погода на неделю", ""),
    ("Москва 27 декабря 2026 время заката солнца", "Москва"),
    ("во сколько рассвет завтра", ""),
])
def test_the_place_is_what_is_left_of_the_query(query, place):
    assert weather.asked(query) == place


@pytest.mark.parametrize("query", [
    "", "курс доллара сегодня", "погода в доме песня ноты", "Рассвет мертвецов фильм", "Закат Европы Шпенглер",
    "почему меняется погода", "как погода влияет на настроение", "самая холодная погода в истории", "приметы о погоде",
])
def test_other_queries_are_not_about_the_weather(query):
    assert weather.asked(query) is None


@pytest.mark.parametrize("query, where", [
    ("погода Москва", "Прогноз погоды: Москва, Россия"),
    ("погода в Москве", "Прогноз погоды: Москва, Россия"),
    ("погода в Париже", "Прогноз погоды: Париж, Иль-де-Франс, Франция"),  # а не латвийская деревня Парижа
    ("погода в Казани", "Прогноз погоды: Казань, Татарстан, Россия"),
    ("погода в Сочи", "Прогноз погоды: Сочи, Краснодарский край, Россия"),
    ("погода завтра", "Прогноз погоды: Казань, Татарстан, Россия"),  # место не назвали — дом
])
def test_the_place_is_found_in_any_form(query, where):
    net = Net()
    row, = weather.rows(query, net, home="Казань")
    assert row["title"] == where and len(net.forecasts) == 1


def test_a_big_city_is_not_searched_twice():
    net = Net()
    weather.rows("погода в Москве", net, home="")
    assert net.names == ["Москва"]


@pytest.mark.parametrize("said, whole", [
    ("Нижнем Новгороде", "Нижний Новгород"), ("Санкт-Петербурге", "Санкт-Петербург"), ("Батайске", "Батайск"),
    ("Ростове-на-Дону", "Ростов-на-Дону"), ("Набережных Челнах", "Набережные Челны"), ("Великих Луках", "Великие Луки"),
    ("Старой Руссе", "Старая Русса"), ("Твери", "Тверь"), ("Анталии", "Анталия"), ("Химках", "Химки"), ("Лондоне", "Лондон"),
    ("Волгограде", "Волгоград"), ("Мытищи", "Мытищи"),
])
def test_names_are_put_into_the_nominative(said, whole):
    assert whole in weather._spellings(said)


def test_unknown_place_has_no_forecast():
    net = Net()
    assert weather.rows("погода в Московской области", net, home="Москва") == [] and not net.forecasts


def test_forecast_is_told_by_days_and_hours_ahead():
    now, today, tomorrow, after = weather.rows("погода Москва", Net(), home="")[0]["body"].split("\n")
    assert now == "Сейчас (08:30): −1, ощущается как −4, туман, ветер 1 м/с."
    assert today == ("сегодня, вс 27.12: от −2 до −1, туман, вероятность осадков 5 %, ветер до 2 м/с; в 9:00 −1, пасмурно; "
                     "в 15:00 −1, пасмурно; в 21:00 −1, пасмурно; восход 08:59, закат 16:01.")  # три часа ночи уже прошли
    assert tomorrow.startswith("завтра, пн 28.12: от −2 до −1, мелкий снег, вероятность осадков 60 %")
    assert "в 3:00 −2, небольшой снег" in tomorrow and "закат 16:02" in tomorrow
    assert after == "послезавтра, вт 29.12: 0, ясно, вероятность осадков 71 %, ветер до 2 м/с."
