"""Доменная модель трека."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field


class TrackStatus(str, enum.Enum):
    """Статусы трека в пайплайне поиска/загрузки."""

    PENDING = "Ожидает"
    FOUND = "Найден"
    DOWNLOADING = "Скачивается"
    DOWNLOADED = "Скачан"
    ERROR = "Ошибка"
    SKIPPED = "Пропущен"


@dataclass
class Track:
    """
    Один трек плейлиста.

    :param artist: исполнитель.
    :param title: название.
    :param status: текущий статус обработки.
    :param video_url: найденный URL видео на YouTube (если найден).
    :param file_path: путь к скачанному MP3 (если скачан).
    :param duration: длительность в секундах (если известна).
    :param db_id: идентификатор в SQLite (None, пока не сохранён).
    """

    artist: str
    title: str
    status: TrackStatus = TrackStatus.PENDING
    video_url: str | None = None
    file_path: str | None = None
    duration: int | None = None
    db_id: int | None = field(default=None)

    @property
    def search_query(self) -> str:
        """Поисковый запрос для ytsearch: «Исполнитель - Название»."""
        return f"{self.artist} - {self.title}".strip(" -")

    @property
    def display_name(self) -> str:
        """Человекочитаемое имя для UI/логов."""
        return self.search_query

    def __hash__(self) -> int:  # для дедупликации в set()
        return hash((self.artist.lower(), self.title.lower()))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Track):
            return NotImplemented
        return (self.artist.lower(), self.title.lower()) == (
            other.artist.lower(),
            other.title.lower(),
        )
