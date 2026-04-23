# SecureChat API v2.0

REST (JSON) + WebSocket. Базовый URL: `https://your-server.ru`.
Все защищённые эндпоинты требуют заголовок
`Authorization: Bearer <access_token>`.

- Swagger UI: **`GET /docs`**
- ReDoc: **`GET /redoc`**
- OpenAPI JSON: **`GET /openapi.json`**

## Роли пользователей

| Роль          | Описание                                                       |
|---------------|----------------------------------------------------------------|
| `admin`       | Полный доступ, экспорт, управление пользователями              |
| `worker`      | Создание заявок по браку и ежедневных отчётов                  |
| `constructor` | Правки в схемах и просмотр брака по участкам                   |
| `manager` / `user` | устаревшие (для совместимости со старой БД)               |

Admin автоматически включает все проверки `require_roles(...)`.

## Авторизация

### POST `/auth/login`
Вход по логину и паролю.

```json
// Запрос
{"login": "admin", "password": "pass123"}

// Ответ 200
{
  "access_token": "eyJhbGciOi...",
  "refresh_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "user": {"id": 1, "login": "admin", "role": "admin", "status": "online", ...}
}
```

### POST `/auth/refresh`
Обновить `access_token` по `refresh_token`. Старый refresh отзывается.

### POST `/auth/logout`
Отозвать `refresh_token`.

### POST `/auth/register`
**Отключено в v2.0**: всегда возвращает `403`.  
Создание пользователей — через `POST /admin/users`.

## Пользователи

### GET `/users`
Список всех пользователей (`UserOut[]`).

### GET `/users/me`
Текущий пользователь.

## Сообщения / Файлы
См. v1.0 — эндпоинты `/messages`, `/files/upload`, `/files/download/{id}`
не изменились; используются в новых модулях для прикрепления фото/схем.

## Админ (роль `admin`)

### POST `/admin/users`
Создать пользователя. Поле `role` принимает значения
`admin | worker | constructor | manager | user`.

```json
{"login": "worker4", "password": "newPass!", "display_name": "Иван", "role": "worker"}
```

### PATCH `/admin/users/{id}`
Обновить (сбросить пароль, сменить роль, (раз)блокировать).

### GET `/admin/audit?limit=200`
Последние N записей аудита — включая `defect.*`, `scheme.*`,
`daily_report.*` события.

## Модуль «Брак» (`/defects`)

### POST `/defects`
Доступ: `worker`, `constructor` (admin тоже).

```json
{
  "description": "Трещина на передней панели, партия 42",
  "photo_file_id": 17,
  "workshop": "Цех 1"
}
```

Поля `description` и `photo_file_id` обязательны (`photo_file_id` —
результат `POST /files/upload`).

### GET `/defects?status=new&workshop=Цех%201&date_from=2026-04-01`
Фильтры: `status`, `workshop`, `author_id`, `date_from`, `date_to`, `limit`.
Worker видит только свои заявки.

### GET `/defects/{id}`
Заявка + массив `comments[]`.

### PATCH `/defects/{id}`
Обновление полей: `description`, `workshop`, `photo_file_id`, `status`.

### POST `/defects/{id}/comments`
```json
{"text": "Взял в работу", "status_change": "in_progress", "screenshot_file_id": 42}
```
Поля `status_change` и `screenshot_file_id` опциональны.

### DELETE `/defects/{id}` *(admin)*

## Модуль «Правки в схемах» (`/schematics`)

### POST `/schematics`
Доступ: `constructor` (и admin).

```json
{
  "title": "Корпус v2: доработка креплений",
  "description": "Отверстия M6 сдвигаются на 3 мм",
  "workshop": "Сборочный",
  "scheme_link": "https://.../link",
  "file_id": 64
}
```

### GET `/schematics?approval_status=pending&workshop=Цех%201`
Фильтры: `approval_status`, `constructor_id`, `workshop`, `date_from`,
`date_to`, `limit`. Constructor видит только свои правки.

### PATCH `/schematics/{id}`
Обновить правку. Поле `approval_status` (`draft|pending|approved|rejected`)
может установить только `admin`.

### GET `/schematics/{id}/versions`
История версий (`SchemeVersionOut[]`).

### POST `/schematics/{id}/versions`
```json
{"file_id": 128, "notes": "Исправлены зазоры"}
```

### DELETE `/schematics/{id}` *(admin)*

## Модуль «Ежедневный отчёт» (`/daily-reports`)

### POST `/daily-reports`
Upsert черновика (по паре `employee_id + report_date`). Доступ: `worker`,
`constructor`.

```json
{
  "report_date": "2026-04-22",
  "tasks": [
    {"text": "Сборка платы №12", "done": true},
    {"text": "Диагностика контроллера", "done": false}
  ]
}
```

### GET `/daily-reports?status=submitted&date_from=2026-04-01`
Обычный пользователь видит только свои отчёты, admin — все.

### PATCH `/daily-reports/{id}`
Частичное обновление `tasks` и/или `status`.

### POST `/daily-reports/{id}/submit`
Перевести статус в `submitted`, заполнить `submitted_at`.

### DELETE `/daily-reports/{id}` *(admin)*

## Экспорт (`/export`)

Все эндпоинты возвращают бинарный ответ с заголовком
`Content-Disposition: attachment; filename*=UTF-8''<name>.<ext>`.

| Endpoint                    | Роль                   | Формат            |
|-----------------------------|------------------------|-------------------|
| `GET /export/defects`       | admin, constructor     | `format=xlsx|pdf` |
| `GET /export/schemes`       | admin                  | `format=xlsx|pdf` |
| `GET /export/daily-reports` | admin                  | `format=xlsx|pdf` |
| `GET /export/summary`       | admin (JSON-сводка)    | `application/json`|

Фильтры идентичны соответствующим `GET /<module>`: `date_from`, `date_to`,
`status`, `workshop`, `author_id`, `employee_id`, `constructor_id`.

## WebSocket `/ws?token=<access_jwt>`
Как в v1.0 — используется для чата и presence, не затрагивает новые модули.

## Ошибки

Все ошибки — JSON `{"detail": "..."}` c HTTP-кодом:
- `401` — не авторизован / неверный токен
- `403` — недостаточно прав (в т.ч. при обращении к `/auth/register`)
- `404` — не найдено
- `409` — конфликт (логин занят и т.п.)
- `413` — файл больше лимита
- `422` — ошибка валидации Pydantic
- `500` — внутренняя ошибка

## Health-check

`GET /health` → `{"status": "ok", "version": "2.0.0"}`.
