"""Резервное копирование БД PostgreSQL и папки uploads/.

Запускается по cron (см. docs/deployment.md).
"""
from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

_logger = logging.getLogger("securechat.backup")


def parse_args() -> argparse.Namespace:
    """Разобрать аргументы командной строки."""
    parser = argparse.ArgumentParser(description="SecureChat backup (pg_dump + uploads archive)")
    parser.add_argument("--env-file", type=Path, default=Path("/opt/securechat/.env"))
    parser.add_argument("--app-dir", type=Path, default=Path("/opt/securechat"))
    parser.add_argument("--out-dir", type=Path, default=Path("/var/backups/securechat"))
    parser.add_argument("--keep", type=int, default=7, help="Сколько дневных копий хранить")
    return parser.parse_args()


def load_env(path: Path) -> dict[str, str]:
    """Простое чтение .env без зависимостей."""
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def run_pg_dump(env: dict[str, str], target: Path) -> None:
    """Сделать pg_dump через docker compose exec (если БД в контейнере)."""
    user = env.get("POSTGRES_USER", "securechat")
    db = env.get("POSTGRES_DB", "securechat")
    _logger.info("pg_dump → %s", target)
    proc_env = dict(os.environ, PGPASSWORD=env.get("POSTGRES_PASSWORD", ""))
    cmd = [
        "docker", "compose", "exec", "-T", "postgres",
        "pg_dump", "-U", user, "-d", db, "--format", "custom",
    ]
    with target.open("wb") as fh:
        subprocess.run(cmd, check=True, stdout=fh, env=proc_env)


def archive_uploads(app_dir: Path, target: Path) -> None:
    """Запаковать папку uploads/ в tar.gz."""
    uploads = app_dir / "backend" / "uploads"
    if not uploads.exists():
        _logger.warning("uploads dir пуст/отсутствует: %s", uploads)
        return
    shutil.make_archive(str(target.with_suffix("")), "gztar", root_dir=str(uploads))


def cleanup(out_dir: Path, keep: int) -> None:
    """Удалить старые копии, оставив последние keep."""
    files = sorted(out_dir.glob("securechat-*.dump"), reverse=True)
    for old in files[keep:]:
        _logger.info("удаление %s", old)
        try:
            old.unlink(missing_ok=True)
            tar = old.with_name(old.stem + "-uploads.tar.gz")
            tar.unlink(missing_ok=True)
        except OSError as exc:
            _logger.warning("не удалось удалить %s: %s", old, exc)


def main() -> int:
    """Точка входа."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    args = parse_args()
    env = load_env(args.env_file)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    dump_path = args.out_dir / f"securechat-{stamp}.dump"
    uploads_path = args.out_dir / f"securechat-{stamp}-uploads.tar.gz"

    os.chdir(args.app_dir)

    try:
        run_pg_dump(env, dump_path)
    except subprocess.CalledProcessError as exc:
        _logger.error("pg_dump не удался: %s", exc)
        return 1

    archive_uploads(args.app_dir, uploads_path)
    cleanup(args.out_dir, args.keep)
    _logger.info("Backup готов: %s (+ uploads %s)", dump_path.name, uploads_path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
