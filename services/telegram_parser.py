"""
telegram_parser.py — извлечение треков из JSON-экспорта Telegram.

Ожидаемая структура (экспорт бота @music_bot или Telegram Desktop):
    {
        "messages": [
            {"text": "Artist - Title", ...},
            {"text": [{"type": "plain", "text": "Artist — Title"}], ...},
            ...
        ]
    }

Парсер устойчив к двум форматам поля ``text``: строка ИЛИ список «entities»
(как в нативном экспорте Telegram Desktop). Дубликаты отсекаются.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from models.track import Track

logger = logging.getLogger(__name__)

# «Исполнитель - Название» с разными видами тире.
_PAIR_RE = re.compile(r"^\s*(.+?)\s[-–—]\s(.+?)\s*$")


class TelegramParser:
    """Парсер локального JSON-файла с треками."""

    def parse(self, json_path: str | Path) -> list[Track]:
        """
        Прочитать файл и вернуть список уникальных треков.

        :param json_path: путь к *.json экспорту.
        :returns: список Track (пустой при ошибке чтения/формата).
        """
        path = Path(json_path)
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError):
            logger.exception("Не удалось прочитать Telegram JSON: %s", path)
            return []

        messages = data.get("messages", [])
        if not isinstance(messages, list):
            logger.error("В JSON нет списка 'messages': %s", path)
            return []

        found: list[Track] = []
        seen: set[Track] = set()
        for msg in messages:
            text = self._extract_text(msg)
            if not text:
                continue
            track = self._parse_line(text)
            if track and track not in seen:
                seen.add(track)
                found.append(track)

        logger.info("Telegram: извлечено %d уникальных треков из %s", len(found), path)
        return found

    @staticmethod
    def _extract_text(message: object) -> str | None:
        """Достать плоский текст из сообщения (строка или список entities)."""
        if not isinstance(message, dict):
            return None
        text = message.get("text")
        if isinstance(text, str):
            return text
        if isinstance(text, list):
            # Нативный экспорт: список из строк и dict-сущностей.
            parts = [
                part if isinstance(part, str) else part.get("text", "")
                for part in text
            ]
            return "".join(parts)
        return None

    @staticmethod
    def _parse_line(line: str) -> Track | None:
        """Разобрать строку «Исполнитель - Название» в Track."""
        match = _PAIR_RE.match(line.strip())
        if not match:
            return None
        artist, title = match.group(1).strip(), match.group(2).strip()
        if len(artist) < 1 or len(title) < 1:
            return None
        return Track(artist=artist, title=title)
