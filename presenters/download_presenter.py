"""
download_presenter.py — оркестрация парсинга и фоновой загрузки треков.

Многопоточность: парсинг сети и скачивание через yt-dlp ДОЛГИЕ и блокирующие.
Если выполнять их в GUI-потоке, окно «зависнет». Поэтому вся тяжёлая работа
вынесена в worker-объект, живущий в отдельном QThread; результаты доставляются
в UI через сигналы (потокобезопасный механизм Qt).
"""
from __future__ import annotations

import logging

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from models.playlist_model import PlaylistModel
from models.track import Track, TrackStatus
from services.telegram_parser import TelegramParser
from services.yandex_parser import YandexParser
from services.yt_downloader import YouTubeDownloader

logger = logging.getLogger(__name__)


class _DownloadWorker(QObject):
    """Worker, выполняющий загрузку списка треков в фоновом потоке."""

    status_changed = pyqtSignal(int, str)          # (row, статус)
    log = pyqtSignal(str)                           # строка лога
    track_ready = pyqtSignal(int, object)          # (row, Track) — обновлён путь
    finished = pyqtSignal()

    def __init__(
        self,
        tracks: list[Track],
        downloader: YouTubeDownloader,
        model: PlaylistModel,
    ) -> None:
        super().__init__()
        self._tracks = tracks
        self._downloader = downloader
        self._model = model
        self._stop_requested = False

    def request_stop(self) -> None:
        """Мягко остановить цикл загрузки после текущего трека."""
        self._stop_requested = True

    def run(self) -> None:
        """Главный цикл: по каждому треку — поиск+скачивание с фолбэком."""
        for row, track in enumerate(self._tracks):
            if self._stop_requested:
                self.log.emit("Загрузка остановлена пользователем.")
                break
            try:
                self.status_changed.emit(row, TrackStatus.DOWNLOADING.value)
                self.log.emit(f"⏬ Ищу и скачиваю: {track.display_name}")

                path = self._downloader.download_or_stream(track)

                if path:
                    self.status_changed.emit(row, TrackStatus.DOWNLOADED.value)
                    self.log.emit(f"✅ Готово: {track.display_name}")
                    if track.db_id is not None:
                        self._model.update_status(
                            track.db_id, TrackStatus.DOWNLOADED, file_path=path
                        )
                    self.track_ready.emit(row, track)
                else:
                    self.status_changed.emit(row, TrackStatus.SKIPPED.value)
                    self.log.emit(f"⚠️ Пропущен (не найден): {track.display_name}")
                    if track.db_id is not None:
                        self._model.update_status(track.db_id, TrackStatus.SKIPPED)
            except Exception:  # noqa: BLE001 — один трек не должен ронять очередь
                logger.exception("Сбой загрузки трека %s", track.display_name)
                self.status_changed.emit(row, TrackStatus.ERROR.value)
                self.log.emit(f"❌ Ошибка: {track.display_name}")

        self.finished.emit()


class DownloadPresenter(QObject):
    """Презентер: парсит источники и запускает фоновую загрузку."""

    def __init__(
        self,
        view: "object",
        model: PlaylistModel,
        downloader: YouTubeDownloader,
        yandex_parser: YandexParser,
        telegram_parser: TelegramParser,
    ) -> None:
        super().__init__()
        self._view = view
        self._model = model
        self._downloader = downloader
        self._yandex = yandex_parser
        self._telegram = telegram_parser
        self._tracks: list[Track] = []

        self._thread: QThread | None = None
        self._worker: _DownloadWorker | None = None

        self._connect_view_signals()

    def _connect_view_signals(self) -> None:
        self._view.btn_load_playlist.clicked.connect(self._on_load_playlist)
        self._view.btn_import_json.clicked.connect(self._on_import_json)

    # ── Парсинг источников ──────────────────────────────────────────────────
    def _on_load_playlist(self) -> None:
        """Загрузить плейлист по ссылке Яндекс.Музыки из поля ввода."""
        url = self._view.url_input.text().strip()
        if not url:
            self._view.append_log("Введите ссылку на плейлист.")
            return
        self._view.append_log(f"🔗 Парсю плейлист: {url}")
        tracks = self._yandex.parse(url)
        self._populate(tracks)

    def _on_import_json(self) -> None:
        """Импортировать треки из выбранного JSON-файла Telegram."""
        path = self._view.ask_open_json()
        if not path:
            return
        self._view.append_log(f"📥 Импорт JSON: {path}")
        tracks = self._telegram.parse(path)
        self._populate(tracks)

    def _populate(self, tracks: list[Track]) -> None:
        """Сохранить треки в БД, показать в таблице, начать загрузку."""
        if not tracks:
            self._view.append_log("Не найдено ни одного трека.")
            return

        self._model.clear()
        for track in tracks:
            self._model.add_track(track)  # проставит track.db_id

        self._tracks = tracks
        self._view.set_tracks(tracks)
        self._view.player_presenter.set_playlist(tracks)
        self._view.append_log(f"Найдено треков: {len(tracks)}. Начинаю загрузку…")
        self._start_download()

    # ── Фоновая загрузка ────────────────────────────────────────────────────
    def _start_download(self) -> None:
        """Запустить worker в отдельном QThread."""
        if self._thread and self._thread.isRunning():
            self._view.append_log("Загрузка уже идёт.")
            return

        self._thread = QThread()
        self._worker = _DownloadWorker(self._tracks, self._downloader, self._model)
        self._worker.moveToThread(self._thread)

        # Сигналы worker → обновления UI (выполняются в GUI-потоке).
        self._thread.started.connect(self._worker.run)
        self._worker.status_changed.connect(self._view.update_track_status)
        self._worker.log.connect(self._view.append_log)
        self._worker.finished.connect(self._on_finished)

        self._thread.start()

    def _on_finished(self) -> None:
        """Корректно завершить поток после окончания загрузки."""
        self._view.append_log("🎉 Загрузка плейлиста завершена.")
        if self._thread:
            self._thread.quit()
            self._thread.wait()
        self._thread = None
        self._worker = None
