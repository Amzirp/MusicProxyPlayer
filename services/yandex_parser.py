"""
yandex_parser.py — извлечение списка треков из публичной ссылки Яндекс.Музыки.

Стратегия (best-effort, без официального API):
  1. Запрашиваем страницу шаринга с МОБИЛЬНЫМ User-Agent (iOS/Android) — мобильный
     фронт отдаёт более «плоский» HTML/JSON, который проще разобрать.
  2. Запрос идёт через ConnectionManager: при блокировке домена music.yandex.*
     автоматически уходит в прокси (подмена IP, обход DPI через туннель).
  3. Пытаемся вытащить встроенный JSON (Sec-data / __NEXT_DATA__). Если структура
     недоступна — откатываемся на грубый regex по парам «Исполнитель - Трек».

ВАЖНО: вёрстка Яндекс.Музыки меняется, поэтому парсер написан устойчиво к сбоям
(любая ошибка → пустой список + лог), а не «жёстко» под один формат.
"""
from __future__ import annotations

import json
import logging
import re

import requests

from models.track import Track
from services.connection_manager import ConnectionManager
from utils import user_agents

logger = logging.getLogger(__name__)

# Грубый запасной паттерн: «Исполнитель - Название» в тексте страницы.
_FALLBACK_PAIR_RE = re.compile(r"([^\n\r<>\"]{1,80}?)\s[-–—]\s([^\n\r<>\"]{1,80})")
# Поиск встроенного состояния страницы.
_NEXT_DATA_RE = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.DOTALL
)


class YandexParser:
    """Парсер публичных плейлистов Яндекс.Музыки."""

    def __init__(self, connection_manager: ConnectionManager) -> None:
        self._cm = connection_manager

    def parse(self, share_url: str) -> list[Track]:
        """
        Вернуть список треков по публичной ссылке плейлиста.

        :param share_url: например https://music.yandex.ru/users/<u>/playlists/<id>
        :returns: список уникальных Track (может быть пустым при недоступности).
        """
        html = self._fetch(share_url)
        if not html:
            return []

        tracks = self._extract_from_next_data(html)
        if tracks:
            logger.info("Яндекс: распарсено %d треков через __NEXT_DATA__", len(tracks))
            return tracks

        tracks = self._extract_by_regex(html)
        logger.info("Яндекс: распарсено %d треков через regex-фолбэк", len(tracks))
        return tracks

    def _fetch(self, url: str) -> str | None:
        """Скачать HTML с мобильным UA и авто-фолбэком на прокси."""
        proxy, ok = self._cm.get_working_route(url)
        proxies = {"http": proxy, "https": proxy} if proxy else None
        headers = {
            "User-Agent": user_agents.random_mobile_ua(),
            "Accept-Language": "ru,en;q=0.9",
        }
        try:
            resp = requests.get(
                url,
                headers=headers,
                proxies=proxies,
                timeout=self._cm.config.direct_timeout + 5,
            )
            resp.raise_for_status()
            return resp.text
        except requests.exceptions.RequestException:
            logger.exception("Не удалось получить страницу Яндекс.Музыки: %s", url)
            return None

    @staticmethod
    def _extract_from_next_data(html: str) -> list[Track]:
        """Попытаться достать треки из встроенного JSON-состояния страницы."""
        match = _NEXT_DATA_RE.search(html)
        if not match:
            return []
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            return []

        found: list[Track] = []
        seen: set[Track] = set()

        def _walk(node: object) -> None:
            """Рекурсивно искать объекты, похожие на трек (title + artists)."""
            if isinstance(node, dict):
                title = node.get("title")
                artists = node.get("artists")
                if isinstance(title, str) and isinstance(artists, list) and artists:
                    names = [
                        a.get("name") for a in artists
                        if isinstance(a, dict) and a.get("name")
                    ]
                    if names:
                        track = Track(artist=", ".join(names), title=title)
                        if track not in seen:
                            seen.add(track)
                            found.append(track)
                for value in node.values():
                    _walk(value)
            elif isinstance(node, list):
                for item in node:
                    _walk(item)

        _walk(data)
        return found

    @staticmethod
    def _extract_by_regex(html: str) -> list[Track]:
        """Запасной разбор: пары «Исполнитель - Трек» из текста."""
        found: list[Track] = []
        seen: set[Track] = set()
        for artist, title in _FALLBACK_PAIR_RE.findall(html):
            artist, title = artist.strip(), title.strip()
            if len(artist) < 2 or len(title) < 2:
                continue
            track = Track(artist=artist, title=title)
            if track not in seen:
                seen.add(track)
                found.append(track)
        return found[:200]  # защита от мусорных совпадений
