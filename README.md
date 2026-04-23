# SecureChat v2.0 — корпоративный мессенджер + производственный учёт

Корпоративный чат и модули производственного учёта для предприятия: сервер на
**FastAPI**, десктоп-клиент на **CustomTkinter** (Windows) и мобильный клиент
на **Kivy / KivyMD** (Android). Сообщения и файлы шифруются **AES-256-GCM**
на сервере, авторизация — **JWT + bcrypt**, ролевой доступ (`admin`,
`worker`, `constructor`), экспорт в **.xlsx / .pdf**.

В v2.0 добавлены три новых модуля: **«Брак»**, **«Правки в схемах»**,
**«Ежедневный отчёт»**, гибридные уведомления **Email + Telegram** (с
fallback в лог), offline-очередь синхронизации на мобильном клиенте и
одноклик-деплой на **Render** / **Railway**.

<details>
<summary>English version</summary>

SecureChat v2.0 is an on-premise corporate messenger extended with three
production-accounting modules: defects, scheme revisions and daily reports.
It keeps a FastAPI backend, a Windows desktop client (CustomTkinter) and an
Android client (Kivy/KivyMD). Encryption at rest uses AES-256-GCM,
authentication is JWT + bcrypt. Role model: `admin`, `worker`, `constructor`.
Reports are exported to Excel and PDF. Notifications work in hybrid mode
(real Email + Telegram delivery with automatic fallback to log).

</details>

---

## Скриншоты / Screenshots

| Desktop (Windows) | Mobile (Android) |
| ----------------- | ---------------- |
| `docs/screenshots/desktop_chat.png` *(placeholder)* | `docs/screenshots/mobile_chat.png` *(placeholder)* |
| `docs/screenshots/desktop_production.png` *(placeholder)* | `docs/screenshots/mobile_production.png` *(placeholder)* |

---

## Демо-доступы (после `seed`)

| Логин     | Пароль    | Роль        |
|-----------|-----------|-------------|
| `admin`   | `pass123` | admin       |
| `worker1` | `pass123` | worker      |
| `constr1` | `pass123` | constructor |

- Swagger UI: `https://<хост>/docs`
- Health-check: `https://<хост>/health`

Генерация демо-данных:

```bash
cd backend
python -m scripts.seed_demo              # идемпотентно
python -m scripts.seed_demo --reset      # очистка + перегенерация
```

Или выставьте `DEMO_SEED_ON_STARTUP=true` в `.env` — сервер сам создаст демо
при первом запуске.

---

## Быстрый старт / Quick start

### 1. Сервер (Docker, локально)

```bash
git clone <repo>
cd "Корпоративный чат SecureChat v1.0"
cp .env.example .env
# Отредактируйте .env: задайте AES_KEY_BASE64, JWT_SECRET, POSTGRES_PASSWORD
docker-compose up -d
# Сервер доступен на http://localhost:8000
# Swagger:             http://localhost:8000/docs
```

### 2. Сервер (Render, one-click demo)

1. Форкните репозиторий на GitHub.
2. В Render Dashboard → **New → Blueprint** → укажите репозиторий.
3. Render развернёт managed PostgreSQL и web-сервис по [`render.yaml`](render.yaml).
4. Установите `DEMO_SEED_ON_STARTUP=true` при первом деплое (после заполнения
   базы — верните обратно в `false`).

Альтернатива — Railway (есть [`railway.json`](railway.json)).

> ⚠️ На бесплатных тарифах файловое хранилище **эфемерное**: вложения в
> `uploads/` теряются при рестарте. Для боевых сценариев подключайте
> S3-совместимое хранилище (Cloudflare R2, Backblaze B2) — см.
> [docs/deployment.md](docs/deployment.md) раздел "Render/Railway".

### 3. Desktop-клиент (Windows)

```powershell
cd desktop
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Сборка EXE:

```powershell
cd desktop
.\build_exe.bat
# Готовый файл: desktop\dist\SecureChat.exe
```

### 4. Mobile-клиент (Android, из Linux/WSL)

```bash
cd mobile
pip install -r requirements.txt
buildozer android debug
# Готовый файл: mobile/bin/SecureChat-2.0.0-debug.apk
```

---

## Архитектура / Architecture

```
securechat_v2/
├── assets/                       — общая иконка приложения
├── backend/                      — сервер FastAPI (REST + WebSocket)
│   ├── app/core/                 — security, crypto (AES-GCM), config, logging
│   ├── app/api/                  — auth, messages, files, users, admin, ws,
│   │                              defects, schematics, daily_reports, export
│   ├── app/db/                   — SQLAlchemy: models.py + production_models.py
│   ├── app/services/             — бизнес-логика + audit_logger, notifications,
│   │                              export_service, demo_seed
│   ├── alembic/versions/         — 0001_initial + 0002_production_modules
│   └── Dockerfile
├── desktop/                      — клиент CustomTkinter (Windows → EXE)
│   ├── src/core/api_client.py    — + defects/schemes/reports/export API
│   ├── src/ui/production_frame.py— контейнер производственных вкладок
│   ├── src/ui/defects_tab.py     — вкладка "Брак"
│   ├── src/ui/schemes_tab.py     — вкладка "Правки в схемах"
│   ├── src/ui/daily_reports_tab.py — вкладка "Ежедневный отчёт"
│   └── src/ui/pdf_viewer.py      — встроенный просмотр PDF + комментарии
├── mobile/                       — клиент Kivy + KivyMD (Android → APK)
│   ├── src/core/api_client.py    — + производственные модули
│   ├── src/core/offline_queue.py — SQLite-очередь отправки
│   ├── src/ui/production_screen.py — табы Брак/Схемы/Отчёт
│   └── buildozer.spec
├── scripts/                      — deploy / backup / release / seed_demo
├── docs/                         — api.md, deployment.md
├── render.yaml                   — one-click deploy на Render.com
├── railway.json                  — конфигурация Railway
└── docker-compose.yml
```

Поток данных:

```
Desktop / Mobile  ──HTTPS + WSS──▶  FastAPI  ──▶  PostgreSQL
                                       │
                                       ├──▶  uploads/ (AES-GCM at rest)
                                       ├──▶  logs/audit.log
                                       └──▶  notifications (Email + Telegram)
```

---

## Модули / Modules

### 📸 Брак (`/defects`)
- `POST /defects` — создание (worker/constructor/admin). Обязательны
  описание и `photo_file_id` (предварительно загрузите через
  `/files/upload`).
- `GET /defects` — worker видит только свои, admin/constructor — все.
- `PATCH /defects/{id}`, `POST /defects/{id}/comments` —
  обновление/комментарии и трекинг статусов (`new` → `in_progress` →
  `resolved` / `rejected`).

### 📐 Правки в схемах (`/schematics`)
- `POST /schematics` — создаёт constructor (или admin) с названием,
  описанием, участком, опциональной ссылкой и файлом схемы.
- `POST /schematics/{id}/versions` — новая версия (новый файл + заметки).
- `GET /schematics/{id}/versions` — история версий.
- Статусы согласования: `draft` → `pending` → `approved` / `rejected`
  (статус меняет admin).

### 📝 Ежедневный отчёт (`/daily-reports`)
- `POST /daily-reports` — upsert по дате, сотрудник редактирует черновик.
- `POST /daily-reports/{id}/submit` — отправка на утверждение.
- `PATCH /daily-reports/{id}` — частичное обновление (tasks / status).

### 📤 Экспорт (`/export`)
- `GET /export/defects?format=xlsx|pdf` — admin/constructor.
- `GET /export/schemes?format=xlsx|pdf` — admin.
- `GET /export/daily-reports?format=xlsx|pdf` — admin.
- Фильтры: `date_from`, `date_to`, `status`, `workshop`, `author_id`,
  `employee_id`, `constructor_id`.

### 🔐 Роли
- `admin` — всё + управление пользователями + экспорт.
- `worker` — брак (создание/свои) и ежедневные отчёты.
- `constructor` — правки схем (свои) + просмотр брака по участкам.
- Публичная регистрация отключена: `POST /auth/register` → 403.
  Пользователи создаются только через `POST /admin/users` (admin-токен).

---

## Документация / Documentation

- [docs/api.md](docs/api.md) — REST endpoints и формат WebSocket-сообщений
- [docs/deployment.md](docs/deployment.md) — пошаговое развёртывание
  (Ubuntu / Docker / Render / Railway)
- [README_КЛИЕНТУ.md](README_%D0%9A%D0%9B%D0%98%D0%95%D0%9D%D0%A2%D0%A3.md) — упрощённая инструкция для конечного пользователя
- [test_data/README.md](test_data/README.md) — ручные сценарии тестирования

### Безопасность
- AES-256-GCM шифрование сообщений и файлов.
- bcrypt для паролей, JWT access + refresh (14 дней ротация).
- TLS обязателен в продакшене (см. `docs/deployment.md`).
- Полный аудит действий: `backend/logs/audit.log` + таблица `audit_events`.
  `audit_logger.log_event` пишет все изменения в модулях брака/схем/отчётов.

### Уведомления
- `NOTIFY_ENABLED=false` (по умолчанию) — только в лог.
- `NOTIFY_ENABLED=true` — гибридный режим: пытаемся отправить через SMTP
  и Telegram Bot API, при таймауте/ошибке — fallback в `audit.log`.

### Offline queue (mobile)
- При отсутствии сети заявки по браку и ежедневные отчёты сохраняются
  в локальной SQLite-очереди (`offline_queue.sqlite3`).
- Фоновый синк повторяет попытки раз в 30 сек; в статусной строке
  отображается «Ожидает синхронизации: N».

---

## Требования / Requirements

- **Сервер:** Linux (Ubuntu 22.04+), Docker 24+, 2 CPU / 4 GB RAM / 50 GB SSD
- **Desktop:** Windows 10/11, Python 3.11+ (или готовый EXE). Для встроенного
  просмотра PDF дополнительно установите `pymupdf`.
- **Mobile:** Android 8.0+, сборка APK — из Linux / WSL через Buildozer

---

## Ограничения MVP / Limitations

- Демо работает на SQLite или free-tier PostgreSQL без репликации.
- Нет интеграции с ERP / 1С — только ручной экспорт .xlsx / .pdf.
- Просмотрщик схем: PDF (через PyMuPDF) и изображения; векторные
  аннотации отложены — вместо них текстовые комментарии + вложение
  скриншотов.
- Offline-синк мобильного клиента — без автоматического conflict-resolution
  (последняя запись перезаписывает предыдущую в рамках одной даты).

---

## 📬 Контакты разработчика / Contacts

**Вова | pycraft-dev**
Python-разработчик • Современные GUI-приложения • Автоматизация

- 📧 [pycraft-dev@21051992.ru](mailto:pycraft-dev@21051992.ru)
- 💬 Telegram: [@Pycraftdev](https://t.me/Pycraftdev)
- 💼 [Kwork](https://kwork.ru/)
- 🐙 [GitHub](https://github.com/)

💡 Нужно похожее приложение под ваши задачи? Напишите — обсудим!

---

## Лицензия / License
Распространяется по лицензии **MIT** — см. [LICENSE](LICENSE).
