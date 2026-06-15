"""
yt_downloader.py — поиск и скачивание аудио с YouTube через yt-dlp.

Как флаги yt-dlp влияют на прохождение трафика и обход блокировок
----------------------------------------------------------------
* ``proxy`` (CLI-эквивалент ``--proxy socks5h://...``):
    Заставляет ВЕСЬ трафик yt-dlp (и API-запросы, и докачку медиа-сегментов с
    googlevideo.com) идти через прокси. Это и есть подмена исходящего IP +
    использование шифрованного туннеля Tor, описанные в connection_manager.py.
    Без этого флага медиа-сегменты пошли бы напрямую и попали под DPI/гео-блок.

* ``nocheckcertificate`` (``--no-check-certificate``):
    Отключает проверку TLS-сертификата. На практике нужно, когда трафик идёт
    через перехватывающий/MITM-узел или нестандартный прокси, который ломает
    валидацию цепочки. ВНИМАНИЕ: это снижает безопасность (нет защиты от MITM),
    поэтому флаг оставлен включаемым и применяется осознанно при фолбэке.

* ``format=bestaudio`` + постпроцессор FFmpegExtractAudio (mp3, quality 0):
    Качаем только аудиодорожку (меньше трафика → меньше шансов на обрыв по
    таймауту на нестабильном канале) и перекодируем в MP3 максимального битрейта.

* ``ytsearchN:<query>``:
    Встроенный поиск YouTube без отдельного API-ключа. N — число кандидатов;
    берём первого валидного. При региональной недоступности первого результата
    повторяем поиск уже через прокси (другая страна) — до MAX_RETRIES попыток.
"""
from __future__ import annotations

import logging
from pathlib import Path

import yt_dlp

from models.track import Track, TrackStatus
from services.connection_manager import ConnectionManager
from utils.logger import get_skipped_logger

logger = logging.getLogger(__name__)
skipped_logger = get_skipped_logger()


class YouTubeDownloader:
    """Скачивает аудио по треку, при блокировке — повторяет через прокси."""

    def __init__(self, connection_manager: ConnectionManager) -> None:
        self._cm = connection_manager
        self._download_dir = Path(self._cm.config.download_dir)
        self._download_dir.mkdir(parents=True, exist_ok=True)

    def _build_opts(self, proxy: str | None) -> dict:
        """
        Собрать конфиг yt-dlp. При ``proxy`` добавляется маршрут через туннель.
        """
        opts: dict = {
            "format": "bestaudio/best",
            "outtmpl": str(self._download_dir / "%(title).80s [%(id)s].%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "default_search": "ytsearch",
            "nocheckcertificate": True,  # см. docstring модуля
            "http_headers": {"User-Agent": self._cm.rotate_user_agent()},
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "0",  # максимальное качество
                }
            ],
        }
        if proxy:
            # КЛЮЧЕВОЙ момент: весь трафик yt-dlp пойдёт через прокси-туннель.
            opts["proxy"] = proxy
        return opts

    def _attempt(self, query: str, proxy: str | None) -> str | None:
        """
        Одна попытка поиска+скачивания. Возвращает путь к MP3 или None.
        """
        opts = self._build_opts(proxy)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"ytsearch1:{query}", download=True)
                entry = info["entries"][0] if "entries" in info else info
                if not entry:
                    return None
                # Имя файла после постпроцессинга в mp3.
                raw_path = Path(ydl.prepare_filename(entry))
                mp3_path = raw_path.with_suffix(".mp3")
                return str(mp3_path) if mp3_path.exists() else str(raw_path)
        except yt_dlp.utils.DownloadError as exc:
            logger.warning("yt-dlp DownloadError (proxy=%s): %s", bool(proxy), exc)
            return None
        except Exception:  # noqa: BLE001 — не роняем пайплайн из-за одного трека
            logger.exception("Непредвиденная ошибка yt-dlp для запроса: %s", query)
            return None

    def download_or_stream(
        self, track: Track, use_proxy_fallback: bool = True
    ) -> str | None:
        """
        Найти и скачать трек. Сначала прямо, при неудаче — через прокси.

        :param track: трек для загрузки.
        :param use_proxy_fallback: разрешить повтор через прокси.
        :returns: путь к MP3 или None при фатальной неудаче (трек пропускается).
        """
        query = track.search_query
        max_retries = max(1, self._cm.config.max_retries)

        # Шаг 1. Определяем маршрут лёгкой пробой к youtube.com (direct → proxy).
        route = self._cm.get_route("https://www.youtube.com")
        proxy = route["proxy"] if route["used_fallback"] else None

        for attempt in range(1, max_retries + 1):
            logger.info(
                "Загрузка «%s» (попытка %d/%d, proxy=%s)",
                query, attempt, max_retries, bool(proxy),
            )
            path = self._attempt(query, proxy)
            if path:
                track.file_path = path
                track.status = TrackStatus.DOWNLOADED
                return path

            # Не вышло. Если ещё не пробовали прокси — включаем его на след. круг.
            if use_proxy_fallback and proxy is None and self._cm.config.is_configured:
                proxy = self._cm.config.proxy_url
                logger.info("Переключаемся на прокси для повторной попытки: %s", proxy)
                continue
            # Прокси уже пробовали или он недоступен — выходим из цикла.
            break

        # Фатально: трек не найден/не скачан — фиксируем и пропускаем.
        track.status = TrackStatus.SKIPPED
        skipped_logger.info("NOT_FOUND | %s", query)
        logger.warning("Трек пропущен (нет результата): %s", query)
        return None
