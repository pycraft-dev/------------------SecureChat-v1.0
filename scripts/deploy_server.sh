#!/usr/bin/env bash
# ================================================================
#  SecureChat — развёртывание сервера на чистом Ubuntu 22.04
#  Использование:   sudo bash deploy_server.sh
# ================================================================
set -euo pipefail

APP_DIR="/opt/securechat"
REPO_URL="${REPO_URL:-}"

log() { printf '\e[32m[deploy]\e[0m %s\n' "$*"; }

if [[ $EUID -ne 0 ]]; then
    log "Запустите от имени root: sudo bash $0"
    exit 1
fi

log "Обновление пакетов..."
apt update && apt upgrade -y
apt install -y ca-certificates curl gnupg git python3-pip

if ! command -v docker >/dev/null 2>&1; then
    log "Установка Docker..."
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
    chmod a+r /etc/apt/keyrings/docker.gpg
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
        > /etc/apt/sources.list.d/docker.list
    apt update
    apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

if [[ -n "$REPO_URL" ]]; then
    if [[ ! -d "$APP_DIR/.git" ]]; then
        log "Клонирование репозитория в $APP_DIR..."
        mkdir -p "$APP_DIR"
        git clone "$REPO_URL" "$APP_DIR"
    else
        log "Обновление репозитория..."
        git -C "$APP_DIR" pull
    fi
fi

if [[ ! -f "$APP_DIR/.env" ]]; then
    log "Создание .env из .env.example — обязательно отредактируйте ключи!"
    cp "$APP_DIR/.env.example" "$APP_DIR/.env"
fi

log "Запуск docker compose..."
docker compose -f "$APP_DIR/docker-compose.yml" --env-file "$APP_DIR/.env" up -d --build

log "Готово. Проверьте: curl http://127.0.0.1:8000/health"
