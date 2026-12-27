# rob_box_llm

Один вид на всех: чат с моделью, синтез и распознавание речи. Сервис снаружи любой, а вызывающий видит одни и те же
типы и одни и те же ошибки. ROS здесь нет.

| Что | Где |
|---|---|
| договор чата: `LLMProvider.complete()` и `stream()`, сообщения, тулы, картинки, `ProviderCapabilities` | `provider.py` |
| DeepSeek, MiniMax, MiMo — по протоколу OpenAI | `providers/` |
| договор синтеза: `TTSProvider`, `TTSSettings`; что сервис умеет — `TTSCapabilities` | `tts.py`, `tts_provider_base.py` |
| синтез и распознавание MiniMax | `providers/minimax_tts.py`, `stt_providers/minimax_provider.py` |
| ошибки: квота, таймаут, ключ, фильтр, «этого модель не умеет» | `errors.py` |
| подставные провайдеры для тестов: `FakeLLMProvider`, `FakeTTSProvider` | `providers/fake.py`, `tts.py` |

Ключи из окружения, повторы и переход к запасному провайдеру — слоем выше, в
[rob_box_harness](../rob_box_harness/README.md). Как к роботу добавить голосовой сервис —
`src/rob_box_voice/README.md` в [его репозитории](https://github.com/krikz/rob_box_project).

## Что надо знать про сервисы

- **MiniMax и MiMo — разные фирмы**: `api.minimax.io` и `api.xiaomimimo.com`. Модель робота названа в одном месте —
  `providers/minimax.py`, `DEFAULT_MODEL`.
- MiniMax отвечает «200» и на отказ: настоящая причина — в `base_resp.status_code` тела. Адаптер переводит её в ошибку.
- Вызовы тулов собираются и в потоке: `stream()` склеивает их аргументы и отдаёт каждый вызов целиком, перед
  последним куском.
- Картинку берут не все модели: список `_MINIMAX_VISION_MODELS` набран пробами, а не по имени. Больше 10 МБ на кадр не
  отправляем.
- Синтезу MiniMax хватает `MINIMAX_API_KEY`. `MINIMAX_GROUP_ID` на `api.minimax.io` не нужен: без него звук приходит,
  а с пустым сервис отвечал «insufficient balance».

## Проверка

```bash
cd src/rob_box_llm && python -m pytest test
```

Сети тесты не трогают. За покрытием синтеза следит CI: шаг «TTS provider coverage gate» в `.github/workflows/ci.yml`.
