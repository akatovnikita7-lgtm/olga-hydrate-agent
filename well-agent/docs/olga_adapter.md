# MCP-сервер OLGA (участник 2): настройка, контракт, ограничения

Ветка: `feat/olga-adapter`, сборка — `Meleshko_integration/windows-demo`. Владелец: участник 2. Каталог: `well-agent/mcp_server/`.

## 1. Статус проверки

**Реальный запуск OLGA через агента подтверждён** (21.11.2026, ноутбук Г. Мелешко, ветка `Meleshko_integration/windows-demo`).
Результат совпал с ручным GUI-расчётом автора модели без расхождений (см. раздел 1.1).

| Что | real (OLGA) | fake (тестовый адаптер) |
|---|---|---|
| Инструменты MCP по stdio, список, схемы | проверено | проверено (`tests/server/test_mcp_stdio.py`) |
| Отказ до запуска: отрицательное время, неизвестный case_id, чужое время | проверено на сервере с реальной моделью (`--negative` → `INVALID_INPUT`) | проверено |
| Подтверждение: нет/чужой токен → `APPROVAL_REQUIRED` | запуск только после «да» в CLI | проверено |
| Изменённая модель → `FINGERPRINT_MISMATCH` | — | проверено |
| Копия в `runs/<run_id>/model`, оригинал не меняется | проверено (`CASE NAME` в `.out` указывает на копию) | проверено |
| Повтор `start_run` → тот же `run_id` | — | проверено |
| Окончание: код возврата + `NORMAL STOP` + тренд до ENDTIME | проверено: код 0, `NORMAL STOP`, тренд до 345600,6 с | проверено |
| Launcher не завершается раньше решателя | проверено: процесс завершился вместе с расчётом, `OLGA_LAUNCHER_DETACHES=false` | — |
| Реальный расчёт OLGA через MCP | **проверено**, `SUCCEEDED`, `adapter_mode: real` | — |
| Признаки `LICENSE_BUSY`, `NO_SOLUTION` | **не проверено**: шаблоны не заданы, реальные сообщения OLGA не получены | проверено на тестовых текстах |
| Таймаут на реальном расчёте | не проверено (расчёт 13 мин при пороге 60 мин) | проверено в тестах |
| Закрытие клиента во время расчёта | проверено (см. 1.2): на Windows расчёт останавливается, `run_id` сохраняется, после перезапуска сервер ставит `FAILED` | — |
| Отказ клиента до вызова сервера | проверено: «переход 0 с» → `INVALID_INPUT` на стороне клиента, сервер не вызывался | — |

Разбор расписания проверен на реальном `case1_obhod.genkey` (вне репозитория):
VALVE-2 `(0,0,1)`, VALVE Separator `(1,1,0)`, Pump `9.989051 → 0 kg/s`, время `(0, 172800, 172860) s`, ENDTIME `345600 s`.

### 1.1. Проверенный прогон

| Параметр | Значение |
|---|---|
| `run_id` | `run_8b9267bc5f0f4a0b925481ef0f72cdd4` |
| `plan_id` | `plan_00f2b3311ac84bf1b4682ef2ce585bf4` |
| `trace_id` | `39db78eaf3e14edeb8a21b3e853e36cb` |
| Отпечаток модели | `sha256:d445bb587e338ce8ada60b3d850b68d7ea8aa41005b4d0eb92c9f5fdad586af6` |
| Версия OLGA | `OLGA 2021.2.0.32322`, FLOWMODEL OLGA HD, 8 ядер |
| Команда | `OLGA-2021.2.0.exe case1_obhod.genkey`, рабочий каталог `runs/<run_id>/model`, `shell=False` |
| Время | старт 15:08:13 UTC, окончание 15:21:35 UTC (13 мин 22 с; по `.out` 801 с; ручной GUI-прогон — 833 с) |
| Код возврата | 0 |
| Проверка файлов | `.out` с `NORMAL STOP IN EXECUTION`, `.tpl` до 345600,6 с, файлы созданы этим запуском |
| Статусы | `execution: SUCCEEDED`, `results_read: OK`, `engineering_assessment: NOT_ASSESSED` (допуски не заданы) |

**Сравнение с ручным расчётом.** Тренд автоматического прогона (`.tpl`, 34 561 момент × 80 переменных) сравнён
с трендом ручного GUI-расчёта автора модели той же версии модели: максимальное расхождение **0,0**, все значения совпадают.
Файлы различаются только заголовком (дата расчёта). `comparison.csv` модуля участника 3 даёт то же (ошибки ~1e-11, округление).
Значения на конец расчёта: расход через байпас и на АГЗУ-2 — 10,147 кг/с; давление после МБСНУ — 12,05 бар.

### 1.2. Что показали журналы 21.11

* **Прерванный запуск** `run_153f395bf3884ec682a7761e67302476` (trace `a3af82ff…`): клиент закрыт в 14:46:43, через 3 мин
  после старта. На Windows вместе с клиентом остановилась OLGA (ограничение SDK, раздел 6). Запись запуска не потерялась:
  при следующем старте сервера (15:08:13) он нашёл, что процесса нет и нормальной остановки нет, и поставил
  `FAILED / SIMULATION_FAILED`. Новый запуск это не заблокировало.
* **Успешный запуск** `run_8b9267bc…` (trace `39db78ea…`): клиентский и серверный журналы связаны через `trace_id`,
  `plan_id`, `run_id`; события сервера: `plan_created` → `approval_accepted` → `kit_copied` → `schedule_verified_in_copy` →
  `process_started` → `process_exited (0)` → `run_finalized (SUCCEEDED)` → `results_read`. `read_run_results` занял 9,4 с
  (построение графиков и таблиц).
* **`call_id` клиента до сервера не доходит:** в серверном журнале `"call_id": null`, хотя клиент создаёт `call_id`
  у себя. Связь вызовов сейчас только по `trace_id` и времени. Исправление на стороне клиента (участник 1):
  передавать `call_id` в аргументах каждого MCP-вызова — сервер его уже принимает и пишет.

Замечание: решатель выдаёт `WARNING 1059: LABEL includes illegal character(s) [,']` для ветки `AGZU 60,7 - AGZU 4`.
На расчёт не влияет; переименование ветки — решение автора модели.

## 2. Инструменты (контракт v1)

Каждый ответ — JSON-конверт: `ok`, `schema_version`, `adapter_mode` (`real`/`fake`), `adapter_version`, `trace_id`, данные или `error`.
Клиент обязан проверять `ok`. Ошибка: `code, message, field, received_value, expected_rule, retryable`.

| Инструмент | Что делает | Запускает OLGA? |
|---|---|---|
| `get_server_status(trace_id)` | конфигурация и её проблемы (без путей и секретов) | нет |
| `read_case_manifest(case_id, trace_id)` | манифест, отпечаток комплекта, расписание, прочитанное из модели | нет |
| `prepare_scenario(case_id, event_time_s, transition_s, end_time_s, trace_id)` | проверка входов, план, `plan_id`, `requires_approval=true` | нет |
| `start_run(plan_id, approval_token, trace_id)` | копия комплекта, обратное чтение расписания, запуск launcher | да |
| `get_run_status(run_id, trace_id)` | `QUEUED/RUNNING/SUCCEEDED/FAILED/CANCELLED`, коды, проверка файлов; процента нет | нет |
| `read_run_results(run_id, trace_id)` | артефакты этого `run_id`, метрики от модуля участника 3, три статуса | нет |

Все инструменты принимают необязательный `call_id` клиента; он попадает в журнал.

Три разных статуса в `read_run_results.statuses`: `execution` (процесс), `results_read` (файлы прочитаны),
`engineering_assessment` (`OK` / `OUT_OF_TOLERANCE` / `NOT_ASSESSED`). Метрики и графики считает модуль участника 3 (`src.results:analyze_run`);
пока инженерные допуски не заданы, оценка — `NOT_ASSESSED` с причиной.

Коды ошибок: `INVALID_INPUT`, `UNIT_AMBIGUOUS`, `UNSUPPORTED_SCENARIO_PARAMETER`, `APPROVAL_REQUIRED`,
`PLAN_NOT_FOUND`, `PLAN_EXPIRED`, `FINGERPRINT_MISMATCH`, `MODEL_SCHEDULE_MISMATCH`, `CASE_KIT_INVALID`,
`SIMULATOR_UNAVAILABLE`, `RUN_LIMIT_REACHED`, `LICENSE_BUSY`, `TIMEOUT`, `NO_SOLUTION`, `SIMULATION_FAILED`,
`INCOMPLETE_RESULT`, `RESULT_PARSE_ERROR`, `RUN_NOT_FOUND`, `RUN_NOT_FINISHED`, `INTERNAL_ERROR`.

## 3. Подтверждение (для участника 1)

```python
from mcp_server.approval import make_approval_token   # только stdlib
token = make_approval_token(os.environ["OLGA_APPROVAL_SECRET"], plan["plan_id"], plan["model_fingerprint"], trace_id)
```

* `trace_id` — тот же, что передан в `prepare_scenario`.
* Токен вычисляет доверенный код CLI **после** явного «да» человека. Секрет не передаётся LLM и не печатается.
* Изменение модели или новый план → нужен новый токен.

## 4. Настройка на компьютере с OLGA (Windows)

Комплект модели хранится **вне** репозитория, например `C:\OLGA_data\MBSNU\` (`case1_obhod.genkey`, `Novosam_T1_HeaderFix.tab`, по желанию `case1_obhod.opi`).

Проверенные значения (OLGA 2021.2, установка по умолчанию):

```powershell
cd well-agent
$env:OLGA_ADAPTER_MODE   = "real"
$env:OLGA_CASE_KIT_DIR   = "C:\OLGA_data\MBSNU"
$env:OLGA_LAUNCHER       = "C:\Program Files\Schlumberger\OLGA 2021.2.0\OlgaExecutables\OLGA-2021.2.0.exe"
$env:OLGA_LAUNCHER_ARGS  = '["{input}"]'
$env:OLGA_APPROVAL_SECRET = "<длинная случайная строка, не коммитить>"
$env:OLGA_RUN_TIMEOUT_S  = "3600"
.\.venv\Scripts\python.exe -m scripts.smoke_client --plan-only
.\.venv\Scripts\python.exe -m scripts.smoke_client
```

Путь к `OLGA-2021.2.0.exe` зависит от установки: проверьте его на своём компьютере. Нужен именно решатель
из папки `OlgaExecutables`, а не графический интерфейс OLGA. Аргументы `-tcp …` из GUI-прогона для пакетного запуска не нужны.

Те же значения можно записать в `well-agent/.env` (его читают `scripts.demo` и `scripts.smoke_client`)
или в JSON-файл: `$env:OLGA_SERVER_CONFIG="C:\OLGA_data\olga_server.json"` (образец — `mcp_server/olga_server.example.json`).
Сам сервер `.env` не читает: переменные ему передаёт клиент.

Плейсхолдеры в `OLGA_LAUNCHER_ARGS`: `{input}` (имя .genkey), `{input_path}`, `{model_dir}`, `{run_dir}`. Другие отклоняются.
Рабочий каталог процесса — `runs/<run_id>/model`. `shell=False`.

### Что ещё не проверено

* Ошибка лицензии и отсутствие решения. Чтобы сервер их распознавал, нужно один раз получить реальное сообщение
  OLGA (например, запуск без доступа к серверу лицензий) и вписать **точный** текст в `OLGA_LICENSE_ERROR_PATTERNS`
  (JSON-список regex), для отсутствия решения — в `OLGA_NO_SOLUTION_PATTERNS`. Пока шаблонов нет, такие ошибки
  возвращаются как `SIMULATION_FAILED` с хвостом журнала решателя.
* Превышение таймаута на реальном расчёте.

## 5. Как определяется успех

`SUCCEEDED` только если: код возврата 0 (если известен; `OLGA_REQUIRE_ZERO_EXIT_CODE`), в `.out` есть `NORMAL STOP IN EXECUTION`,
тренд доходит до `ENDTIME` (допуск 20 с), файлы созданы после старта этого запуска. Старые файлы другого запуска не принимаются: каждый запуск в своём каталоге.

## 6. Известные ограничения

* **Windows + stdio:** SDK MCP помещает процесс сервера в Job Object с `KILL_ON_JOB_CLOSE`. При закрытии клиента будет завершён и дочерний процесс OLGA (подтверждено 21.11, раздел 1.2). Для видео клиент должен оставаться открытым до конечного состояния. Запись `run.json` сохранится, и `get_run_status` после перезапуска сообщит `FAILED` с хвостом журнала. На macOS/Linux расчёт запускается в отдельной сессии и переживает клиент.
* **Окружение stdio-сервера:** SDK MCP передаёт серверу только короткий список системных переменных
  (на Windows — `PATH`, `SYSTEMROOT`, `TEMP`, `APPDATA` и ещё несколько). Переменные лицензии OLGA и, например,
  `COMPUTERNAME`/`PROGRAMDATA` иначе не дойдут до OLGA. `scripts/smoke_client.py` передаёт явно: `OLGA_*`,
  переменные с `LICENSE` в имени, системные пути и имена из `OLGA_PASSTHROUGH_ENV`. Клиент участника 1 должен
  делать так же (функцию `server_env()` можно взять из скрипта). Если ручной запуск работает, а через MCP — ошибка
  лицензии, первым делом сравните `set` в консоли и окружение сервера.
* Отмена расчёта не реализована: при `timeout_exceeded` сервер возвращает `pid` и инструкцию; процессы OLGA массово не завершаются.
* После перезапуска сервера код возврата неизвестен: решение принимается по файлам (`exit_code_note`).
* Лимит параллельности — `OLGA_MAX_CONCURRENT_RUNS` (по умолчанию 1).

## 7. Журнал

`logs/server.jsonl` (или `OLGA_LOG_DIR`): `tool_call_received`, `validation_passed`, `plan_created`, `approval_rejected/accepted`,
`kit_copied`, `schedule_verified_in_copy`, `process_started`, `process_exited`, `run_finalized`, `results_read`, `timeout_exceeded`, `tool_call_completed` (с `duration_ms`).
Каждое событие содержит `trace_id`; после появления — `plan_id`, `run_id`. Токен маскируется (`***`). Локальные пути заменяются на `<run_dir>`/`<path>`.

## 8. Подключение модуля участника 3

Функция по умолчанию: `src.results:analyze_run(model_dir: Path, manifest: dict, run_info: dict) -> dict`
с ключами `metrics`, `series`, `assessment`, `artifacts`. Изменить: `OLGA_RESULTS_ANALYZER="модуль:функция"`.
Контрольные точки и единицы — в `mcp_server/cases/mbsnu_bypass_96h.json` (`checkpoints`).

## 9. Тесты

```powershell
.\.venv\Scripts\python.exe -m pytest tests/server -q
```

Все серверные тесты используют синтетический мини-комплект и `mcp_server/testing/fake_olga.py`, явно помеченный как FAKE.
В режиме `real` сервер отказывается работать с fake_olga, в режиме `fake` — с любым другим launcher.

## 10. Наблюдения по комплекту модели (для участников 3 и 5)

* В трендах нет положения клапанов (VALVOP); состояние клапанов видно только по расписанию и расходам.
* `DTPLOT=10 с`: в окно перехода 60 с попадает ~6–7 точек. Для графика перехода этого мало; уточнить с автором модели.
* Профили (`.ppl`) сохранены только на 0 с и в конце.
* Подача Pump видна как `GT` ветви `PUMP TUBE - COPY` со знаком минус.
* По трендам прогона автора: сразу после переключения (≈172900 с) расход в ветви `AGZU 6 - AGZU 4` кратковременно отрицательный (≈ −0,36 кг/с); к 180000 с поток через байпас ≈ 10,19 кг/с, на АГЗУ-2 ≈ 10,39 кг/с, к 96 ч оба ≈ 10,15 кг/с. Это вопрос к инженерной проверке, а не к серверу.

## 11. Скрипты и запускалки участника 2

Все берут настройки `OLGA_*` из окружения или `well-agent/.env`. Файлы `.cmd` — для Windows, запускаются двойным щелчком из папки `well-agent`.

| Файл | Что делает | Запускает OLGA? |
|---|---|---|
| `check_olga.cmd` | план без расчёта: комплект, отпечаток, расписание (`smoke_client --plan-only`) | нет |
| `olga_error_checks.cmd` (`scripts/olga_error_checks.py`) | **проверка устойчивости**: 13 ошибочных запросов к серверу (отрицательное и нулевое время, текст вместо числа, не подготовленные 10 ч и 120 ч, неизвестный сценарий, запуск без подтверждения и с поддельным токеном, несуществующие план и запуск, ответ «нет»). По каждому — код, поле, причина; плюс проверка, что `process_started` нет и число запусков не изменилось. Отчёт `logs/error_checks_<время>.md` | нет |
| `olga_negative_check.cmd` | отказ сервера при −3600 с → `INVALID_INPUT`, `start_run` не вызывается | нет |
| `olga_smoke_run.cmd` | полная MCP-цепочка без LLM: план → «да» → запуск → статус → результаты | да, после «да» |
| `olga_manual_run.cmd` (`scripts/olga_manual_run.py`) | запуск OLGA **вне MCP и LLM** на копии модели (стр. 11, шаг 3); отчёт `runs/manual_<время>/manual_run_report.json`: exe, аргументы, каталог, время, код возврата, новые файлы, версия OLGA | да, после «да» |
| `olga_verify_run.cmd` (`scripts/verify_run.py`) | проверка готового запуска по файлам: `run.json`, `NORMAL STOP`, версия OLGA, расчёт в копии, тренд до ENDTIME, отпечаток копии; по желанию — оригинал (`--kit`) и сравнение с ручным `.tpl` (`--reference-tpl`) | нет |

Пример полной проверки прогона:

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_run runs\run_<id> --kit C:\OLGA_data\MBSNU --reference-tpl C:\OLGA_data\manual\case1_obhod.tpl --json verify_report.json
```

Проверка прогона 21.11 этим скриптом: **PASSED** по всем 11 пунктам, расхождение с ручным `.tpl` — 0,0.

Ручной запуск через `olga_manual_run` не учитывается лимитом одновременных расчётов сервера: не запускайте его,
пока идёт расчёт через агента.
