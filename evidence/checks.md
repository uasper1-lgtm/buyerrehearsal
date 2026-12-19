# Отчёт о проверках BuyerRehearsal

Дата: 2026-12-19. Рабочая директория: `C:\Users\User\OneDrive\Ilya\Работа\ХАКАТОНЫ\Marry_Shipmas`.

## 1. Команды и фактические результаты

| Команда | Результат |
| --- | --- |
| `uv run python manage.py check` | `System check identified no issues (0 silenced).` |
| `uv run python manage.py migrate` | Применены `0002`, `0003`; существующие аккаунты и прогресс сохранены. |
| `.venv/Scripts/python.exe manage.py test buyerrehearsal tools.studio_check tools.call_check` | **52 теста, OK** (49 Django, включая 8 feedback-тестов, + 2 studio-браузера + 1 видео). |
| `uv run python manage.py makemigrations --dry-run --check` | `No changes detected`. |
| `uv run ruff check buyerrehearsal tools` | `All checks passed!` |
| `.venv/Scripts/python.exe manage.py backup_db` | `Backup: .local/backups/app-20261219-181624.sqlite3 (91 profiles before cleanup, integrity ok)`; тестовые аккаунты удалены, исходные 3 гостя и 2 отчёта сохранены. |
| `.venv/Scripts/python.exe manage.py send_reminders` | Первый запуск: 2 уведомления; повторный: 0. |
| `.venv/Scripts/python.exe tools/mailbox.py --last 2 --links` | Прочитаны письма из `.local/mail`, ссылки найдены. |
| `node --check buyerrehearsal/static/{app,studio,assistant,account}.js` | Синтаксис OK. |
| `python tools/assistant_check.py` | `3D gesture OK`; `2D fallback OK`. |
| Живой WikiVibe `/api/voice` | `enabled True`; вопрос получен; `deepseek-v4.1-flash`, latency 5520 ms, 17 completion, 219 prompt, 3.08 tok/s, status received. |

Полный прогон 52 тестов: `Ran 52 tests in 61.612s — OK`.

## 2. Браузерные прогоны

Playwright, Chromium (channel `chrome`), искусственные камера/микрофон (`--use-fake-device-for-media-stream`, `--use-fake-ui-for-media-stream`), SwiftShader для 3D.

| Сценарий | Фактический результат |
| --- | --- |
| Главная, 1440×1000 | Hero, 3D-canvas, 3 сценария, навигация, аккаунт; JS-ошибок нет. |
| Главная, 390×844 | Нет горизонтального переполнения; нижняя навигация; hero 480px; кнопка жеста читаема. |
| Пять языков | `ru`, `zh`, `es`, `kk`, `en`: `<html lang>` и навигация переключились; прогресс не сброшен. |
| Язык практики | При интерфейсе `en` и практике `ru` покупатель говорит по-русски; сценарий не сброшен. |
| Сценарий, 4 хода | Ветвление: opening → probe → objection → close → done; итог `accepted`, конкретное действие/ответственный/срок; разбор с двумя сильными сторонами и правками. |
| Урок | Первое задание; сервер вернул `ok`, объяснение; прогресс обновлён. |
| Текстовая репетиция | Отчёт с текстовым каналом, без выдуманных голоса/камеры/пульса; расшифровка сохранена только при согласии. |
| Видеостудия | Камера 720p, анализ, расшифровка-имитация, отчёт; отключение микрофона/распознавания не запускает отложенный ответ. |
| Видеокомната 2 клиента | В обоих окнах `remote.videoWidth=720`, аудиодорожка 1. |
| 3D-жест | Состояние `gesture`, две руки/ладони в кадре; подпись «Two options…». |
| 3D fallback | При `--disable-webgl` canvas отсутствует, показан `2D fallback`, JS-ошибок нет. |
| Reduced motion / пауза | Профиль `motion=reduced`, звук выключен; canvas работает, кнопка паузы переключается. |
| Мобильная студия | 390×844, камера, анализ, отчёт; переполнения нет. |
| Запись к коучу | Слот, резерв, подтверждение, ICS; уведомления созданы. |
| Восстановление пароля | Письмо в `.local/mail` → страница reset → новый пароль; повторная ссылка отклоняется (unit). |
| Подтверждение email | Письмо → verify page → `email_verified=True`; повторная ссылка показывает used. |

Скриншоты: `evidence/screenshots/` (desktop home, scenarios, scenario detail, debrief, report with transcript, assistant gesture, mobile home/scenarios/progress).

## 3. Ограничения доказательств

- Браузерные тесты не доказывают качество живого распознавания речи и живого голоса. Они проверяют поведение приложения с имитацией `SpeechRecognition` и искусственными медиа.
- Видео проверено на двух клиентах Chrome на одной машине. Второе физическое устройство, мобильная сеть, TURN и слабая связь не проверены.
- Agentverse/ASI:One, Nebius, SMTP и TURN не проверены без доступов. Локальные ветки и отсутствие ложного «отправлено» проверены.
- Реальный датчик пульса не подключён; CSV-парсер и отказ при плохом покрытии проверены.
- 3D проверен в Chromium/SwiftShader; слабые мобильные GPU и WebGL1 не проверялись отдельно.
- Эффективность упражнений на людях не измерялась. Исследовательские методы — гипотезы, а не доказанный рост.
- YouTube-видео не открывались. Использованы официальные страницы Vinh Giang, Duarte и TED; см. `research/10_speaker_methods.md`.

## 4. Скриншоты

| Файл | Что показывает |
| --- | --- |
| `evidence/screenshots/desktop-home.png` | Главная с 3D-помощником и миссией дня. |
| `evidence/screenshots/desktop-scenarios.png` | Библиотека 12 сценариев. |
| `evidence/screenshots/desktop-scenario-detail.png` | Роль, контекст, цель, ограничения, факты, трудные вопросы, бриф. |
| `evidence/screenshots/desktop-debrief.png` | Разбор разговора с осями, сильными сторонами, правками и следующем шагом. |
| `evidence/screenshots/desktop-report-transcript.png` | Отчёт с текстовой расшифровкой, экспортом и честными недоступными каналами. |
| `evidence/screenshots/desktop-dialogue.png` | Диалог с Мирой: голос/клавиатура, сценарий и настройки. |
| `evidence/screenshots/desktop-dialogue-answer.png` | Ответ в диалоге, живая расшифровка и следующий вопрос. |
| `evidence/screenshots/desktop-dialogue-report.png` | Разбор после диалога. |
| `evidence/screenshots/mobile-dialogue.png` | Мобильный диалог 390×844. |
| `evidence/screenshots/assistant-gesture.png` | 3D-жест двумя открытыми ладонями. |
| `evidence/screenshots/mobile-home.png` | Мобильная главная 390×844. |
| `evidence/screenshots/mobile-scenarios.png` | Мобильный каталог. |
| `evidence/screenshots/mobile-progress.png` | Мобильный прогресс. |

Все примеры вымышленные. Это не записи реальных пользователей.

## 5. Повторная проверка ассистента и речи

Дата: 2026-12-19, после 17:00 UTC. Отдельный прогон после смены AI-маршрута на WikiVibe.

### Причина «неработающего» ассистента

На `127.0.0.1:8000` с 03:54 работал старый процесс `runserver`. Он отдавал `/api/init` без
`speakers`, поэтому `studio()` падал на `state.speakers['pitch_60']` до навешивания
обработчиков: мини-ассистент не монтировался, кнопки студии не реагировали. Старые процессы
остановлены, сервер перезапущен с `uv run --env-file .env python manage.py runserver
127.0.0.1:8000 --noreload`. После перезапуска `#studio-assistant` монтирует canvas,
обработчики `#start`/`#preview`/`#speech` присутствуют, JS-ошибок нет.

### Фактические проверки

| Проверка | Результат |
| --- | --- |
| `uv run python manage.py test buyerrehearsal` | 49 тестов, OK (41 основных + 8 feedback) |
| `uv run python manage.py test tools.studio_check` | 2 теста, OK; жизненный цикл распознавания с имитацией API |
| `uv run python tools/assistant_check.py` | `3D gesture OK`, `2D fallback OK` |
| `ruff check buyerrehearsal tools` | `All checks passed!` |
| Живой AI-вопрос через UI студии | `deepseek-v4.1-flash`, ответ получен, `usage` и маршрут `AI coach · cloud` отображены |
| TTS в headed Chrome | события `start`/`boundary`/`end` для `en-US`, `ru-RU`, `es-ES`, `kk-KZ`; прямая проверка `zh-CN` прервана предыдущим utterance, приложение отменяет старую речь перед новой |
| STT с искусственным аудио | Chrome `SpeechRecognition` дал `start` → `soundstart` → `speechstart` → `result`; распознана фраза покупателя, произнесённая TTS (акустическое эхо), и отброшена, пока `speaking=true` |
| Живой микрофон (Intel Smart Sound) | TTS через динамики → микрофон: распознано «for example we cut on morning time by 40% for 300 new hires», реплика попала в расшифровку, авто-переход отправил её в WikiVibe, ответ `deepseek-v4.1-flash` получен за 10.96 с и озвучен |
| Статическая демонстрация | `tools/build_showcase.py` собирает `dist`; студия, Mira, локальный следующий вопрос, переключение `en`/`ru` и отчёт работают без сервера, JS-ошибок нет |
| Защита от шума | финалы короче 3 символов и приветствия (`hi`, `hello`, `test`, `привет` и т.п.) не становятся репликой и не запускают AI; `test_trivial_speech_is_not_a_turn` |

`getVoices()` в автоматизированном Chrome возвращает пустой список, поэтому выбор конкретного
голоса по языку этим прогоном не доказан. Физический микрофон проверен акустическим loopback
(динамики → микрофон); живая человеческая речь, гарнитура, шум и эхо не проверялись.