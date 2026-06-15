"""
player_presenter.py — управление воспроизведением (MVP «Presenter»).

Инкапсулирует QMediaPlayer/QAudioOutput и переводит действия пользователя
(Play/Pause/Stop/Next/Prev/громкость/перемотка) в вызовы движка, а события
движка — в обновления View. View сам не знает про QMediaPlayer.
"""
from __future__ import annotations

import logging

from PyQt6.QtCore import QObject, QUrl
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

from models.track import Track

logger = logging.getLogger(__name__)


class PlayerPresenter(QObject):
    """Презентер аудиоплеера."""

    def __init__(self, view: "object") -> None:  # MainWindow (избегаем цикл-импорта)
        super().__init__()
        self._view = view
        self._tracks: list[Track] = []
        self._index: int = -1

        self._player = QMediaPlayer()
        self._audio = QAudioOutput()
        self._player.setAudioOutput(self._audio)
        self._audio.setVolume(0.6)

        self._connect_engine_signals()
        self._connect_view_signals()

    # ── Подписка на события движка ──────────────────────────────────────────
    def _connect_engine_signals(self) -> None:
        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(self._on_duration)
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.mediaStatusChanged.connect(self._on_media_status)

    # ── Подписка на кнопки View ─────────────────────────────────────────────
    def _connect_view_signals(self) -> None:
        v = self._view
        v.btn_play.clicked.connect(self.play)
        v.btn_pause.clicked.connect(self.pause)
        v.btn_stop.clicked.connect(self.stop)
        v.btn_next.clicked.connect(self.next_track)
        v.btn_prev.clicked.connect(self.previous_track)
        v.volume_slider.valueChanged.connect(self.set_volume)
        v.progress_slider.sliderMoved.connect(self.seek)
        v.track_table.cellDoubleClicked.connect(self._on_row_double_clicked)

    # ── Плейлист ────────────────────────────────────────────────────────────
    def set_playlist(self, tracks: list[Track]) -> None:
        """Обновить плейлист презентера (вызывается после загрузки/импорта)."""
        self._tracks = tracks
        self._index = -1

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        """Двойной клик по строке таблицы — играть этот трек."""
        if 0 <= row < len(self._tracks):
            self._index = row
            self._load_current()
            self.play()

    # ── Команды управления ──────────────────────────────────────────────────
    def play(self) -> None:
        """Старт/возобновление. Если ничего не выбрано — берём первый скачанный."""
        if self._index == -1:
            first = self._first_playable_index()
            if first is None:
                self._view.append_log("Нет скачанных треков для воспроизведения.")
                return
            self._index = first
            self._load_current()
        self._player.play()

    def pause(self) -> None:
        """Пауза."""
        self._player.pause()

    def stop(self) -> None:
        """Стоп."""
        self._player.stop()

    def next_track(self) -> None:
        """Следующий доступный трек."""
        nxt = self._next_playable_index(self._index)
        if nxt is not None:
            self._index = nxt
            self._load_current()
            self._player.play()

    def previous_track(self) -> None:
        """Предыдущий доступный трек."""
        prev = self._next_playable_index(self._index, step=-1)
        if prev is not None:
            self._index = prev
            self._load_current()
            self._player.play()

    def set_volume(self, value: int) -> None:
        """Громкость 0..100 → 0.0..1.0 для QAudioOutput."""
        self._audio.setVolume(max(0, min(100, value)) / 100.0)

    def seek(self, position_ms: int) -> None:
        """Перемотка на позицию в миллисекундах."""
        self._player.setPosition(position_ms)

    # ── Вспомогательное ─────────────────────────────────────────────────────
    def _load_current(self) -> None:
        track = self._tracks[self._index]
        if not track.file_path:
            self._view.append_log(f"Трек ещё не скачан: {track.display_name}")
            return
        self._player.setSource(QUrl.fromLocalFile(track.file_path))
        self._view.set_now_playing(self._index, track.display_name)

    def _first_playable_index(self) -> int | None:
        for i, t in enumerate(self._tracks):
            if t.file_path:
                return i
        return None

    def _next_playable_index(self, start: int, step: int = 1) -> int | None:
        i = start + step
        while 0 <= i < len(self._tracks):
            if self._tracks[i].file_path:
                return i
            i += step
        return None

    # ── Реакция на события движка ───────────────────────────────────────────
    def _on_position(self, pos: int) -> None:
        self._view.update_progress(pos)

    def _on_duration(self, dur: int) -> None:
        self._view.set_progress_range(dur)

    def _on_state(self, state: QMediaPlayer.PlaybackState) -> None:
        logger.debug("Состояние плеера: %s", state)

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        # Авто-переход к следующему треку по окончании текущего.
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.next_track()
