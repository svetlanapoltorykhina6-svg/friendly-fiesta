# Техническое задание: Telegram Mini App "Запись на встречу"

## 1. Назначение

Нужно добавить Telegram Mini App к существующему Telegram-боту записи на встречу. Mini App должен быть дополнением к боту, а не заменой. Пользователь создает заявку в Mini App, администратор согласует или отклоняет заявку в Telegram-боте или во вкладке `Админ` внутри Mini App.

Текущий bot flow, webhook и production deploy должны продолжить работать как сейчас.

## 2. Контекст проекта

- Репозиторий: `telegram-calendar-bot`
- Локальная папка: `/Users/svetlana/Desktop/синхронизация с Googlкалендарем`
- Production-домен: `https://calendar.treeboxfree.ru`
- Mini App URL: `https://calendar.treeboxfree.ru/miniapp/`
- Сервер: `132.243.23.203`
- Автодеплой: GitHub Actions после push в `main`

Текущий стек:

- Python
- FastAPI
- aiogram
- PostgreSQL
- Redis
- SQLAlchemy/Alembic
- Docker Compose
- Caddy reverse proxy
- Google Calendar API

## 3. Цели

- Сделать удобный клиентский интерфейс записи внутри Telegram.
- Переиспользовать существующие services и БД.
- Сохранять заявки Mini App в PostgreSQL `meeting_requests`.
- Использовать Redis для временного удержания слотов.
- Создавать событие в Google Calendar только после согласования админом.
- Не ломать текущий Telegram-бот.

## 4. Что не входит в v1

- Ввод причины отклонения админом.
- Редактирование заявки.
- Перенос встречи пользователем.
- Многоязычность.
- Отдельная frontend-сборка через Vite/Node.
- Замена текущего Telegram bot flow.

## 5. Роли

### Клиент

Клиент открывает Mini App, создает заявку, смотрит свои заявки и может отменить pending-заявку.

Доступ разрешен только пользователям из текущей логики приватного бота:

- `ALLOWED_TELEGRAM_IDS`;
- если список пуст, fallback на `ADMIN_TELEGRAM_IDS`.

### Администратор

Администратор из `ADMIN_TELEGRAM_IDS` получает заявку в Telegram и может обработать ее двумя способами:

- через Telegram-кнопки;
- через вкладку `Админ` в Mini App.

Доступные действия:

- `Согласовать`;
- `Отклонить`.

В v1 админ не вводит причину отклонения.

## 6. Авторизация

Mini App использует Telegram WebApp `initData`.

Backend должен:

1. Получить raw `initData`.
2. Проверить подпись через `TELEGRAM_BOT_TOKEN`.
3. Проверить `auth_date`.
4. Считать `initData` действительным 24 часа.
5. Извлечь Telegram user.
6. Проверить доступ по `ALLOWED_TELEGRAM_IDS` / admin fallback.
7. Найти или создать пользователя в `users`.

Email из формы не сохранять автоматически в `User.email`; email хранится только в конкретной заявке `meeting_requests.email`.

## 7. Основные сценарии

### Создание заявки

1. Пользователь открывает Mini App из бота.
2. Открывается вкладка `Запись`.
3. Пользователь выбирает длительность: `15`, `30`, `45`, `60`, `90` минут.
4. Пользователь выбирает дату.
5. Пользователь выбирает свободное время.
6. Пользователь вводит тему, email и описание.
7. Пользователь видит экран подтверждения.
8. Пользователь нажимает `Отправить заявку`.
9. Backend повторно проверяет доступность слота.
10. Backend создает pending-заявку в PostgreSQL.
11. Backend ставит Redis hold.
12. Backend отправляет пользователю сообщение в Telegram.
13. Backend отправляет админам сообщение в Telegram с кнопками.
14. Mini App показывает success screen.

### Просмотр заявок

Во вкладке `Заявки` показываются все заявки пользователя.

В карточке заявки:

- дата/время;
- длительность;
- тема;
- email;
- статус;
- Google Meet ссылка после согласования;
- текст `Заявка отклонена`, если заявка отклонена;
- кнопка `Отменить`, если заявка pending.

### Отмена заявки

1. Пользователь нажимает `Отменить`.
2. Mini App показывает подтверждение `Отменить заявку?`.
3. Backend проверяет владельца заявки.
4. Backend проверяет статус `pending`.
5. Backend ставит статус `cancelled_by_user`.
6. Backend заполняет `cancelled_at`.
7. Backend уведомляет админа в Telegram.
8. Mini App обновляет список заявок.

### Согласование админом через Telegram

1. Админ получает Telegram-сообщение.
2. В сообщении указан источник: `Mini App`.
3. Админ нажимает `Согласовать`.
4. Backend находит заявку в PostgreSQL.
5. Backend проверяет статус `pending`.
6. Backend создает событие в Google Calendar.
7. Backend сохраняет:
   - `status = approved`;
   - `approved_at`;
   - `google_event_id`;
   - `google_event_link`;
   - `google_meet_link`.
8. Пользователь получает Telegram-уведомление.

### Отклонение админом

1. Админ нажимает `Отклонить`.
2. Backend находит заявку в PostgreSQL.
3. Backend проверяет статус `pending`.
4. Backend ставит:
   - `status = rejected`;
   - `rejected_at`.
5. Пользователь получает Telegram-уведомление.

Причина отклонения в v1 не вводится.

### Согласование админом через Mini App

1. Админ открывает Mini App.
2. Backend определяет админскую роль по `ADMIN_TELEGRAM_IDS`.
3. В нижней навигации появляется вкладка `Админ`.
4. Админ видит pending-заявки.
5. Админ нажимает `Согласовать`.
6. Backend создает событие в Google Calendar.
7. Backend обновляет заявку:
   - `status = approved`;
   - `approved_at`;
   - `google_event_id`;
   - `google_event_link`;
   - `google_meet_link`.
8. Пользователь получает Telegram-уведомление.
9. Список заявок в админской вкладке обновляется.

### Отклонение админом через Mini App

1. Админ открывает вкладку `Админ`.
2. Админ нажимает `Отклонить`.
3. Backend проверяет, что заявка существует и находится в статусе `pending`.
4. Backend ставит:
   - `status = rejected`;
   - `rejected_at`.
5. Пользователь получает Telegram-уведомление.
6. Список заявок в админской вкладке обновляется.

## 8. Экраны Mini App

### Общая навигация

Нижние вкладки:

- `Запись`;
- `Заявки`.
- `Админ` - только для пользователей из `ADMIN_TELEGRAM_IDS`.

### Вкладка "Запись"

Практичный экран, где сразу видны действия:

- заголовок `Запись на встречу`;
- выбор длительности;
- выбор даты;
- выбор времени;
- форма заявки;
- подтверждение;
- success screen.

Рабочие часы на экране не показывать.

### Выбор длительности

Варианты:

- `15 мин`;
- `30 мин`;
- `45 мин`;
- `60 мин`;
- `90 мин`.

Выбранная длительность подсвечивается.

### Выбор даты

Формат даты:

- `Пн, 8 июля`.

Для v1 предпочтительно показывать только даты со свободными слотами.

### Выбор времени

Показывать только свободные слоты.

Если слот стал недоступен при отправке:

> Этот слот уже занят. Выберите другое время.

### Форма

Поля:

- тема встречи;
- email;
- описание.

Валидация:

- тема: 3-120 символов;
- email: валидный email;
- описание: необязательное, максимум 2000 символов.

### Подтверждение

Показывать:

- дату;
- время;
- длительность;
- тему;
- email;
- описание.

Основная кнопка:

- `Отправить заявку`.

Вторичная кнопка:

- `Изменить`.

### Success screen

Текст:

> Заявка отправлена на согласование.

Действия:

- перейти во вкладку `Заявки`;
- закрыть Mini App.

### Вкладка "Заявки"

Показывать все заявки пользователя. Для pending-заявок показывать кнопку отмены.

### Вкладка "Админ"

Показывается только администраторам.

Содержимое:

- список pending-заявок;
- дата/время;
- длительность;
- тема;
- email;
- статус;
- кнопка `Согласовать`;
- кнопка `Отклонить`.

После обработки заявки список обновляется.

## 9. Дизайн

- Название: `Запись на встречу`.
- Стиль: мягкий минималистичный.
- Основной акцент: небесно-голубой.
- Фон: фото моря из `/Users/svetlana/Downloads/379287599886816863.jpeg`.
- Будущий путь asset: `src/bot_helper/static/miniapp/background.jpeg`.
- Фото использовать прямо как фон Mini App.
- Поверх фото нужна светлая полупрозрачная вуаль для читаемости.
- Панели: светлые, мягкие, слегка прозрачные.
- Кнопки: небесно-голубые.

Рекомендуемые статусы:

- pending: мягкий желтый/персиковый;
- approved: мягкий зеленый/мятный;
- rejected: мягкий розово-красный;
- cancelled: серый.

## 10. Backend API

Все endpoints Mini App должны быть отдельно от текущего Telegram webhook.

### `GET /miniapp/`

Отдает статический frontend Mini App.

### `POST /miniapp/api/auth/verify`

Проверяет Telegram `initData`.

Request:

```json
{
  "init_data": "query_id=...&user=...&auth_date=...&hash=..."
}
```

Response:

```json
{
  "user": {
    "telegram_id": 123456789,
    "first_name": "Name",
    "username": "username",
    "role": "client"
  },
  "is_allowed": true
}
```

Ошибки:

- `401` - initData отсутствует, некорректно или просрочено;
- `403` - пользователь не разрешен.

### `GET /miniapp/api/config`

Response:

```json
{
  "timezone": "Europe/Moscow",
  "allowed_meeting_durations": [15, 30, 45, 60, 90],
  "booking_horizon_days": 14,
  "default_duration_minutes": 30
}
```

### `GET /miniapp/api/slots`

Query:

- `date=YYYY-MM-DD`;
- `duration_minutes=30`.

Response:

```json
{
  "date": "2026-07-08",
  "duration_minutes": 30,
  "slots": [
    {
      "start_at": "2026-07-08T07:00:00+00:00",
      "end_at": "2026-07-08T07:30:00+00:00",
      "local_date": "2026-07-08",
      "local_start_time": "10:00",
      "local_end_time": "10:30",
      "label": "10:00"
    }
  ]
}
```

### `POST /miniapp/api/requests`

Request:

```json
{
  "start_at": "2026-07-08T07:00:00+00:00",
  "duration_minutes": 30,
  "title": "Обсудить проект",
  "email": "user@example.com",
  "description": "Краткое описание"
}
```

Response 201:

```json
{
  "request": {
    "id": "uuid",
    "status": "pending",
    "title": "Обсудить проект",
    "email": "user@example.com",
    "description": "Краткое описание",
    "start_at": "2026-07-08T07:00:00+00:00",
    "end_at": "2026-07-08T07:30:00+00:00",
    "duration_minutes": 30,
    "google_meet_link": null
  }
}
```

Ошибки:

- `400` - ошибка валидации;
- `409` - слот уже занят или временно удержан.

### `GET /miniapp/api/requests`

Возвращает все заявки текущего пользователя.

### `POST /miniapp/api/requests/{request_id}/cancel`

Отменяет pending-заявку пользователя.

Ошибки:

- `403` - заявка не принадлежит пользователю;
- `404` - заявка не найдена;
- `409` - заявка уже обработана и не может быть отменена.

### `GET /miniapp/api/admin/requests`

Возвращает pending-заявки для админской вкладки Mini App.

Доступ: только пользователи из `ADMIN_TELEGRAM_IDS`.

Response:

```json
{
  "requests": [
    {
      "id": "uuid",
      "status": "pending",
      "title": "Обсудить проект",
      "email": "user@example.com",
      "description": "Краткое описание",
      "start_at": "2026-07-08T07:00:00+00:00",
      "end_at": "2026-07-08T07:30:00+00:00",
      "local_date_label": "Пн, 8 июля",
      "local_time_label": "10:00-10:30",
      "duration_minutes": 30,
      "google_event_link": null,
      "google_meet_link": null
    }
  ]
}
```

### `POST /miniapp/api/admin/requests/{request_id}/approve`

Согласует pending-заявку из админской вкладки.

Доступ: только пользователи из `ADMIN_TELEGRAM_IDS`.

Поведение:

- проверяет статус заявки;
- создает событие в Google Calendar;
- сохраняет Google Calendar данные;
- переводит заявку в `approved`;
- отправляет пользователю Telegram-уведомление.

Ошибки:

- `403` - пользователь не админ;
- `404` - заявка не найдена;
- `409` - заявка уже обработана;
- `502/503` - ошибка Google Calendar или конфигурации.

### `POST /miniapp/api/admin/requests/{request_id}/reject`

Отклоняет pending-заявку из админской вкладки.

Доступ: только пользователи из `ADMIN_TELEGRAM_IDS`.

Поведение:

- проверяет статус заявки;
- переводит заявку в `rejected`;
- заполняет `rejected_at`;
- отправляет пользователю Telegram-уведомление.

Ошибки:

- `403` - пользователь не админ;
- `404` - заявка не найдена;
- `409` - заявка уже обработана.

## 11. Переиспользование существующих сервисов

Использовать:

- `AvailabilityService`;
- `MeetingRequestService`;
- `RedisPendingHoldProvider`;
- `GoogleCalendarClient`;
- модели `User` и `MeetingRequest`;
- PostgreSQL;
- Redis.

`MeetingRequestService` нужно расширить, чтобы он учитывал выбранную пользователем длительность, а не только `settings.meeting_duration_minutes`.

## 12. Рекомендуемые новые файлы

```text
src/bot_helper/miniapp/
  __init__.py
  routes.py
  auth.py
  schemas.py
  dependencies.py

src/bot_helper/static/miniapp/
  index.html
  app.css
  app.js
  background.jpeg

src/bot_helper/services/
  request_approval.py
  notifications.py
```

## 13. Что не менять без необходимости

- `src/bot_helper/api/routes.py` - не менять поведение `/health`, `/ready`, `/telegram/webhook/{secret}`.
- `src/bot_helper/bot/dispatcher.py` - не переписывать текущий bot flow.
- `src/bot_helper/core/config.py` - не менять существующие env secrets.
- `docker-compose.prod.yml` - не ломать текущий production backend.
- `deploy/Caddyfile` - менять только при необходимости для Telegram WebView.
- `migrations/versions/20260618_0001_initial_schema.py` - не править старую миграцию.

## 14. Интеграция с ботом

Добавить:

- команду `/app`;
- кнопку открытия Mini App.

URL:

```text
https://calendar.treeboxfree.ru/miniapp/
```

Открывать через Telegram `WebAppInfo`.

## 15. Telegram-уведомления

### Новая заявка админу

```text
Новая заявка на встречу

Источник: Mini App
Дата: ...
Время: ...
Длительность: ...
Тема: ...
Email: ...

Выберите действие:
```

### Пользователю после создания

```text
Заявка отправлена на согласование.

Дата: ...
Время: ...
Длительность: ...
Тема: ...
```

### Пользователю после согласования

```text
Встреча подтверждена.

Дата: ...
Время: ...
Длительность: ...
Тема: ...
Google Meet: ...
```

### Пользователю после отклонения

```text
Заявка на встречу отклонена.

Дата: ...
Время: ...
Длительность: ...
Тема: ...
```

### Админу после отмены

```text
Пользователь отменил заявку.

Дата: ...
Время: ...
Длительность: ...
Тема: ...
Email: ...
```

## 16. БД и статусы

Статусы:

- `pending`;
- `approved`;
- `rejected`;
- `cancelled_by_user`;
- `conflict`;
- `failed`.

При создании Mini App заявки:

- `status = pending`.

При отмене:

- `status = cancelled_by_user`;
- заполнить `cancelled_at`.

При согласовании:

- `status = approved`;
- заполнить `approved_at`;
- сохранить Google Calendar данные.

При отклонении:

- `status = rejected`;
- заполнить `rejected_at`.

Idempotency key:

```text
miniapp:{user_id}:{start_at_iso}:{duration_minutes}
```

## 17. Конкурентность

При создании заявки:

1. Проверить duration.
2. Повторно проверить доступность слота.
3. Поставить Redis hold через `nx`.
4. Если hold не создан, вернуть `409`.
5. Сохранить заявку в PostgreSQL.

Pending-заявки и active holds должны учитываться при расчете свободных слотов.

## 18. Google Calendar

Событие создается только после согласования админом.

При ошибке Google Calendar:

- заявка остается `pending`;
- админ получает сообщение об ошибке;
- согласование можно повторить.

## 19. Деплой

Mini App должен открываться по:

```text
https://calendar.treeboxfree.ru/miniapp/
```

В v1 frontend отдается тем же FastAPI backend как статические файлы.

Преимущества:

- нет отдельного frontend container;
- нет Node/Vite build;
- меньше изменений в Docker Compose;
- меньше риск сломать production.

Caddy можно оставить как reverse proxy на backend. Headers проверить в Telegram WebView. Если `X-Frame-Options: DENY` мешает, менять точечно для `/miniapp/`.

## 20. Тесты

Добавить тесты:

- проверка Telegram `initData`;
- просроченное `initData`;
- некорректная подпись;
- allowed/forbidden users;
- `GET /miniapp/api/config`;
- `GET /miniapp/api/slots`;
- `POST /miniapp/api/requests`;
- `GET /miniapp/api/requests`;
- `POST /miniapp/api/requests/{id}/cancel`;
- DB-backed approve/reject;
- Google Calendar success/error;
- regression `/health`, `/ready`, `/telegram/webhook/{secret}`.

## 21. Риски

### Сломать текущий бот

Меры:

- отдельный router `/miniapp/...`;
- не менять webhook;
- не переписывать bot flow;
- regression-тесты.

### Двойное бронирование

Меры:

- повторная проверка availability;
- Redis hold с `nx`;
- учет pending-заявок;
- idempotency key.

### Расхождение логики

Меры:

- использовать существующие services;
- не дублировать правила во frontend.

### Проблемы Telegram WebView/Caddy

Меры:

- smoke-test в Telegram;
- headers менять только точечно.

## 22. Этапы внедрения

1. Финализировать ТЗ и API-контракт.
2. Добавить backend `/miniapp/api/...`.
3. Добавить DB-backed создание, отмену и список заявок.
4. Добавить DB-backed approve/reject для Mini App заявок в Telegram callbacks.
5. Добавить статический frontend.
6. Добавить команду `/app` и кнопку открытия Mini App.
7. Прогнать тесты.
8. Проверить локально.
9. Деплой через GitHub Actions.
10. Smoke-test на production.

## 23. Критерии приемки

Mini App готов, если:

- открывается из Telegram-бота;
- проверяет пользователя через `initData`;
- запрещает доступ неразрешенным пользователям;
- показывает вкладки `Запись` и `Заявки`;
- позволяет выбрать длительность, дату и время;
- валидирует тему, email и описание;
- создает pending-заявку в PostgreSQL;
- удерживает слот через Redis;
- показывает success screen;
- отправляет пользователю Telegram-сообщение;
- отправляет админу Telegram-сообщение с кнопками;
- админ может согласовать заявку;
- при согласовании создается событие в Google Calendar;
- Google Meet ссылка отображается после согласования;
- админ может отклонить заявку;
- пользователь может отменить pending-заявку;
- админ получает уведомление об отмене;
- текущий Telegram bot flow продолжает работать;
- `/health`, `/ready`, `/telegram/webhook/{secret}` работают как раньше;
- тесты проходят.
