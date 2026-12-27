# rob_box_core

Договоры, которыми пользуются сразу и ядро, и робот: форма сообщений, имена топиков, таблицы, у которых должен быть
один хозяин. Импортируется без ROS: где нужен `rclpy`, он подключается внутри функции или приходит узлом-параметром.

| О чём | Модули |
|---|---|
| речь робота: что сказать, кому и каким голосом; кто говорит, тот зовёт этого клиента | `utterance.py`, `speech_client.py` |
| лицо и события хода; состояние голоса для шлема и кольца | `expression_client.py`, `voice_state.py` |
| тулы: каталог, порт исполнителя, какие из них музыкальные, разметка вызова в тексте | `tool_catalog.py`, `ports.py`, `music_tools.py`, `tool_call_markup.py` |
| кто говорит: результат узнавания, клички, описание персонажа, «мусорные» имена | `speaker_wire.py`, `epithets.py`, `persona.py`, `speaker_names.py` |
| что расслышано: гипотезы распознавания, нарезка на фразы, слова темы | `stt_hypotheses.py`, `speech_segmentation.py`, `topic_words.py` |
| мост к шлему Quest и команды аватару | `bridge_protocol.py`, `avatar_command.py` |
| память на диске: где файл и как меняется его схема | `tools_db.py`, `migrations/` |
| свежее из сети: поиск — один на робота и колонку; погоду, новости и курсы он спрашивает не у поисковиков | `web_search.py`, `weather.py`, `news.py`, `rates.py` |
| у робота: батарея, трансформы, классы предметов, режим прогона, запуск голоса | `battery.py`, `tf_lookup.py`, `object_classes.py`, `e2e_mode.py`, `dialog_engine.py` |
| служебное | `message_gate.py`, `metrics_server.py`, `provider_publisher.py`, `token_estimate.py`, `msg_stub.py`, `tools/` |

Каталог тулов у робота свой: `docker/sound/config/tool_catalog.json`, хост берёт его по `ROB_BOX_TOOL_CATALOG`.
`_tool_catalog_data.py` — каталог по умолчанию, для колонки, консоли и тестов; новый тул ядра вписывают туда руками.

Новое кладите сюда, только если этим пользуются и ядро, и робот. Нужно одному — пусть там и живёт.

## Проверка

```bash
cd src/rob_box_core && python -m pytest test
```
