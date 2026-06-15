"""
main.py — точка входа MusicProxyPlayer.

Собирает граф зависимостей MVP: модели, сервисы (включая ConnectionManager),
презентеры и главное окно. Затем запускает цикл событий Qt.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from models.playlist_model import PlaylistModel
from presenters.download_presenter import DownloadPresenter
from presenters.player_presenter import PlayerPresenter
from services.connection_manager import ConnectionManager
from services.telegram_parser import TelegramParser
from services.yandex_parser import YandexParser
from services.yt_downloader import YouTubeDownloader
from utils.logger import setup_logging
from views.main_window import MainWindow

ENV_PATH = ".env" if Path(".env").exists() else ".env.example"


def main() -> int:
    """Инициализировать приложение и запустить GUI."""
    setup_logging()
    logger = logging.getLogger("main")
    logger.info("Запуск MusicProxyPlayer (env=%s)", ENV_PATH)

    try:
        app = QApplication(sys.argv)

        # ── Сервисы / модели ────────────────────────────────────────────────
        connection_manager = ConnectionManager(ENV_PATH)
        playlist_model = PlaylistModel()
        downloader = YouTubeDownloader(connection_manager)
        yandex_parser = YandexParser(connection_manager)
        telegram_parser = TelegramParser()

        # ── View ────────────────────────────────────────────────────────────
        window = MainWindow()

        # ── Презентеры ──────────────────────────────────────────────────────
        player_presenter = PlayerPresenter(window)
        window.player_presenter = player_presenter  # для двойного клика по строке

        download_presenter = DownloadPresenter(
            view=window,
            model=playlist_model,
            downloader=downloader,
            yandex_parser=yandex_parser,
            telegram_parser=telegram_parser,
        )
        # Держим ссылку, чтобы GC не собрал презентер.
        window._download_presenter = download_presenter  # type: ignore[attr-defined]

        # Восстановление кэша: показать ранее загруженные треки.
        cached = playlist_model.get_all()
        if cached:
            window.set_tracks(cached)
            player_presenter.set_playlist(cached)
            window.append_log(f"Восстановлено из кэша: {len(cached)} треков.")

        window.show()
        exit_code = app.exec()
        playlist_model.close()
        return exit_code
    except Exception:  # noqa: BLE001 — финальный барьер с логированием
        logging.getLogger("main").exception("Фатальная ошибка запуска")
        return 1


if __name__ == "__main__":
    sys.exit(main())
