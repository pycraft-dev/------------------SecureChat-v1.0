# Развёртывание SecureChat на сервере в РФ

Инструкция ориентирована на **Ubuntu 22.04 LTS** + Docker.
Рекомендованные хостинги: Timeweb Cloud, Reg.ru, Selectel (Москва / СПб).

## 1. Требования к серверу

| Параметр | Минимум | Рекомендуется |
| -------- | ------- | ------------- |
| CPU      | 2       | 4             |
| RAM      | 4 ГБ    | 8 ГБ          |
| Диск     | 50 ГБ   | 100 ГБ SSD    |
| ОС       | Ubuntu 22.04 | Ubuntu 22.04 |

Дополнительно: домен (например, `chat.company.ru`) с A-записью на IP сервера.

## 2. Установка Docker + Compose

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl gnupg

sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER   # перелогиньтесь после этой команды
```

## 3. Клонирование репозитория

```bash
sudo mkdir -p /opt/securechat && sudo chown $USER /opt/securechat
cd /opt/securechat
git clone <ВАШ_РЕПО> .
```

## 4. Генерация ключей

```bash
# AES-ключ (ровно 32 байта, base64)
python3 -c "import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"

# JWT secret (достаточно длинной случайной строки)
python3 -c "import secrets;print(secrets.token_urlsafe(64))"
```

## 5. Заполнение `.env`

```bash
cp .env.example .env
nano .env
```

Обязательно переопределите:
- `POSTGRES_PASSWORD` — сильный пароль БД
- `AES_KEY_BASE64` — полученный 32-байтный ключ
- `JWT_SECRET` — случайная строка
- `CORS_ORIGINS` — ваш домен (`https://chat.company.ru`)
- `SERVER_URL` — чтобы клиенты видели публичный адрес

## 6. Запуск

```bash
docker compose up -d
docker compose logs -f backend   # убедитесь, что нет ошибок
curl http://127.0.0.1:8000/health
# {"status":"ok","version":"1.0.0"}
```

## 7. HTTPS через Caddy или Nginx + Let's Encrypt

Рекомендуется поставить reverse-proxy (Caddy — проще всего):

```bash
sudo apt install -y caddy
sudo tee /etc/caddy/Caddyfile > /dev/null <<EOF
chat.company.ru {
    reverse_proxy 127.0.0.1:8000
}
EOF
sudo systemctl reload caddy
```

Caddy сам получит TLS-сертификат Let's Encrypt.

## 8. Резервное копирование

Скрипт `scripts/backup_db.py` делает dump PostgreSQL и архивирует `backend/uploads/`.
Добавьте в cron:

```bash
crontab -e
# Ежедневно в 03:00
0 3 * * * /usr/bin/python3 /opt/securechat/scripts/backup_db.py
```

## 9. Мониторинг

Uptime Kuma (бесплатный open-source):

```bash
docker run -d --restart=always -p 3001:3001 \
  -v uptime-kuma:/app/data --name uptime-kuma louislam/uptime-kuma:1
```

Добавьте мониторинг URL `https://chat.company.ru/health` каждые 60 секунд.

## 10. Первичный вход администратора

При первом старте backend автоматически создаёт пользователя:
- **login:** `admin`
- **password:** `pass123` *(демо-значение; поменяйте сразу в продакшене)*

**СРАЗУ смените пароль:**

```bash
curl -X POST https://chat.company.ru/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"login":"admin","password":"pass123"}'
# сохраните access_token

curl -X PATCH https://chat.company.ru/admin/users/1 \
  -H "Authorization: Bearer <ACCESS>" \
  -H "Content-Type: application/json" \
  -d '{"password":"<ОЧЕНЬ_СЛОЖНЫЙ_ПАРОЛЬ>"}'
```

## 11. Обновление

```bash
cd /opt/securechat
git pull
docker compose pull
docker compose up -d --build
```

## Безопасность

- Ограничьте доступ к SSH по ключу; отключите вход по паролю.
- Настройте fw: `ufw allow 22,80,443/tcp` + `ufw enable`.
- Периодически ротируйте `AES_KEY_BASE64` и `JWT_SECRET` (потребует повторного логина).
- Храните `.env` и бэкапы с ограничением доступа (`chmod 600 .env`).

---

## 12. Render.com (демо)

Для быстрого демо-развёртывания используйте
[`render.yaml`](../render.yaml):

1. Форкните репозиторий на GitHub.
2. Render Dashboard → **New → Blueprint** → указать репозиторий.
3. Render автоматически создаст managed **PostgreSQL** и web-сервис по
   `backend/Dockerfile`.
4. Переменные `JWT_SECRET` и `AES_KEY_BASE64` сгенерируются автоматически
   (`generateValue: true`).
5. `DEMO_SEED_ON_STARTUP=true` уже выставлен в `render.yaml` — при первом
   запуске создастся демо (admin/worker1/constr1). После этого
   установите `false` и перезапустите сервис.
6. Swagger доступен по адресу `https://<app>.onrender.com/docs`.

### Эфемерное файловое хранилище

Free/Starter-тарифы Render и Railway имеют **эфемерную** файловую систему:
папки `uploads/` и `logs/` очищаются при каждом деплое/рестарте. Для боевых
сценариев подключайте S3-совместимое хранилище:

- Cloudflare R2 (бесплатный тир до 10 ГБ + бесплатные egress):
  https://developers.cloudflare.com/r2/
- Backblaze B2 (10 ГБ бесплатно):
  https://www.backblaze.com/cloud-storage

В проекте пока используется локальный `UPLOAD_DIR` — под S3 требуется
расширение `file_service.py` на boto3 или `r2-client`, это roadmap
следующей итерации. Для демо перед заказчиком достаточно предупредить:
«файлы после рестарта сервиса пропадают, тестируйте сценарии «одним махом»».

## 13. Railway

1. Railway Dashboard → **New Project → Deploy from GitHub repo**.
2. Railway распознает [`railway.json`](../railway.json) и `backend/Dockerfile`.
3. Добавьте сервис PostgreSQL (Add Service → Database → PostgreSQL).
4. В переменных web-сервиса укажите
   `DATABASE_URL=${{Postgres.DATABASE_URL}}` (используется reference).
5. Задайте `JWT_SECRET`, `AES_KEY_BASE64`, при желании `NOTIFY_*`.
6. `Settings → Networking → Generate Domain` — получите публичный URL.

## 14. Уведомления (Email + Telegram)

Хранит поведение в переменных окружения:

| Переменная             | Назначение                                            |
|------------------------|-------------------------------------------------------|
| `NOTIFY_ENABLED=false` | Общий выключатель. `false` — только лог.              |
| `SMTP_HOST`            | Хост SMTP (например, `smtp.gmail.com`)               |
| `SMTP_PORT`            | `465` для SSL, `587` для STARTTLS (по умолчанию)     |
| `SMTP_USER` / `SMTP_PASSWORD` | Авторизация (App Password / SMTP-ключ)         |
| `NOTIFY_EMAIL_TO`      | Адрес получателя уведомлений                         |
| `TELEGRAM_BOT_TOKEN`   | Токен бота (у BotFather)                              |
| `TELEGRAM_CHAT_ID`     | chat_id чата / канала / пользователя                 |

Гибридный алгоритм:
1. Если `NOTIFY_ENABLED=false` → только лог.
2. Параллельно пытаемся отправить email и telegram с таймаутом ~6 сек.
3. Ошибки/таймауты не ломают обработку API-запроса; результат пишется в
   `backend/logs/audit.log` и `backend/logs/app.log`.

## 15. Демо-данные

```bash
# Однократная генерация
cd backend
python -m scripts.seed_demo

# Полный reset + перегенерация
python -m scripts.seed_demo --reset
```

Или выставьте `DEMO_SEED_ON_STARTUP=true` — сервер сам создаст демо при
старте (идемпотентно: повторные запуски не плодят дубликаты).
