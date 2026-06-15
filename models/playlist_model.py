"""SQLite-хранилище плейлиста и истории треков."""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from models.track import Track, TrackStatus

logger = logging.getLogger(__name__)


class PlaylistModel:
    """
    Слой доступа к данным поверх SQLite.

    Хранит треки текущего плейлиста: исполнитель, название, статус, путь к файлу.
    Используется как кэш — повторно запущенное приложение видит ранее
    загруженные треки и не качает их заново.
    """

    def __init__(self, db_path: str | Path = "musicproxy.sqlite") -> None:
        self._db_path = str(db_path)
        # check_same_thread=False — модель дёргается из worker-потоков загрузки.
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        """Создать таблицы, если их ещё нет."""
        try:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tracks (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    artist     TEXT NOT NULL,
                    title      TEXT NOT NULL,
                    status     TEXT NOT NULL DEFAULT 'Ожидает',
                    video_url  TEXT,
                    file_path  TEXT,
                    duration   INTEGER,
                    created_at TEXT DEFAULT (datetime('now')),
                    UNIQUE(artist, title)
                )
                """
            )
            self._conn.commit()
        except sqlite3.Error:
            logger.exception("Не удалось создать схему БД")
            raise

    def add_track(self, track: Track) -> int:
        """
        Добавить трек (или вернуть id существующего по паре artist+title).

        :returns: db_id трека.
        """
        try:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO tracks (artist, title, status) VALUES (?, ?, ?)",
                (track.artist, track.title, track.status.value),
            )
            self._conn.commit()
            if cur.lastrowid:
                track.db_id = cur.lastrowid
                return cur.lastrowid
            row = self._conn.execute(
                "SELECT id FROM tracks WHERE artist = ? AND title = ?",
                (track.artist, track.title),
            ).fetchone()
            track.db_id = row["id"]
            return row["id"]
        except sqlite3.Error:
            logger.exception("Ошибка добавления трека %s", track.display_name)
            raise

    def update_status(
        self,
        db_id: int,
        status: TrackStatus,
        *,
        video_url: str | None = None,
        file_path: str | None = None,
    ) -> None:
        """Обновить статус (и опционально URL/путь) трека."""
        try:
            self._conn.execute(
                """
                UPDATE tracks
                   SET status = ?,
                       video_url = COALESCE(?, video_url),
                       file_path = COALESCE(?, file_path)
                 WHERE id = ?
                """,
                (status.value, video_url, file_path, db_id),
            )
            self._conn.commit()
        except sqlite3.Error:
            logger.exception("Ошибка обновления статуса трека id=%s", db_id)

    def get_all(self) -> list[Track]:
        """Вернуть все треки из БД как список Track."""
        rows = self._conn.execute(
            "SELECT * FROM tracks ORDER BY id"
        ).fetchall()
        return [
            Track(
                artist=r["artist"],
                title=r["title"],
                status=TrackStatus(r["status"]),
                video_url=r["video_url"],
                file_path=r["file_path"],
                duration=r["duration"],
                db_id=r["id"],
            )
            for r in rows
        ]

    def clear(self) -> None:
        """Очистить плейлист (новый импорт)."""
        try:
            self._conn.execute("DELETE FROM tracks")
            self._conn.commit()
        except sqlite3.Error:
            logger.exception("Ошибка очистки плейлиста")

    def close(self) -> None:
        """Закрыть соединение с БД."""
        self._conn.close()
