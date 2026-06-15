"""Централизованная настройка логирования в файлы и консоль."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

_APP_LOG = LOG_DIR / "app.log"
_SKIPPED_LOG = LOG_DIR / "skipped_tracks.log"


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """
    Сконфигурировать корневой логгер: вывод в logs/app.log и в stderr.

    Все модули используют ``logging.getLogger(__name__)`` и наследуют этот хендлер.
    """
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    file_handler = logging.FileHandler(_APP_LOG, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    return root


def get_skipped_logger() -> logging.Logger:
    """
    Отдельный логгер для пропущенных треков (logs/skipped_tracks.log).

    По требованию ТЗ: трек, который не удалось найти/скачать, фиксируется
    в выделенный файл, чтобы пользователь мог разобрать его вручную.
    """
    logger = logging.getLogger("skipped_tracks")
    if not logger.handlers:
        handler = logging.FileHandler(_SKIPPED_LOG, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s | %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
