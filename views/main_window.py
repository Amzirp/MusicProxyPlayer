"""
main_window.py — главное окно (View в MVP).

Содержит ТОЛЬКО виджеты и тонкие методы их обновления. Вся логика (парсинг,
загрузка, воспроизведение) живёт в презентерах, которые подписываются на
сигналы кнопок этого окна.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from models.track import Track

# Цвета статусов для наглядности в таблице.
_STATUS_COLORS = {
    "Скачан": "#22c55e",
    "Найден": "#38bdf8",
    "Скачивается": "#f59e0b",
    "Ошибка": "#ef4444",
    "Пропущен": "#94a3b8",
    "Ожидает": "#cbd5e1",
}


class MainWindow(QWidget):
    """Главное окно приложения."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MusicProxyPlayer — аудиоплеер с обходом блокировок")
        self.resize(900, 640)

        # Презентер плеера присваивается в main.py (нужен для двойного клика).
        self.player_presenter: object | None = None

        self._build_ui()

    # ── Построение интерфейса ───────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        # 1. Строка источника: ввод ссылки + кнопки загрузки/импорта.
        source_row = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText(
            "Ссылка на публичный плейлист Яндекс.Музыки…"
        )
        self.btn_load_playlist = QPushButton("Загрузить плейлист")
        self.btn_import_json = QPushButton("Импорт JSON (Telegram)")
        source_row.addWidget(self.url_input, stretch=1)
        source_row.addWidget(self.btn_load_playlist)
        source_row.addWidget(self.btn_import_json)
        root.addLayout(source_row)

        # 2. Таблица треков: №, Исполнитель, Название, Статус.
        self.track_table = QTableWidget(0, 4)
        self.track_table.setHorizontalHeaderLabels(
            ["№", "Исполнитель", "Название", "Статус"]
        )
        header = self.track_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.track_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.track_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        root.addWidget(self.track_table, stretch=3)

        # 3. «Сейчас играет» + прогресс трека.
        self.now_playing = QLabel("Готов к работе. Двойной клик по треку — играть.")
        root.addWidget(self.now_playing)

        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 0)
        root.addWidget(self.progress_slider)

        # 4. Панель управления плеером.
        controls = QHBoxLayout()
        self.btn_prev = QPushButton("⏮")
        self.btn_play = QPushButton("▶")
        self.btn_pause = QPushButton("⏸")
        self.btn_stop = QPushButton("⏹")
        self.btn_next = QPushButton("⏭")
        for btn in (self.btn_prev, self.btn_play, self.btn_pause,
                    self.btn_stop, self.btn_next):
            btn.setFixedWidth(56)
            controls.addWidget(btn)

        controls.addSpacing(20)
        controls.addWidget(QLabel("🔊"))
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(60)
        self.volume_slider.setFixedWidth(160)
        controls.addWidget(self.volume_slider)
        controls.addStretch(1)
        root.addLayout(controls)

        # 5. Лог в реальном времени.
        root.addWidget(QLabel("Журнал:"))
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(150)
        root.addWidget(self.log_view, stretch=1)

    # ── Методы обновления (вызываются презентерами) ─────────────────────────
    def append_log(self, message: str) -> None:
        """Добавить строку в журнал и прокрутить вниз."""
        self.log_view.append(message)
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def set_tracks(self, tracks: list[Track]) -> None:
        """Полностью перерисовать таблицу по списку треков."""
        self.track_table.setRowCount(len(tracks))
        for row, track in enumerate(tracks):
            self.track_table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
            self.track_table.setItem(row, 1, QTableWidgetItem(track.artist))
            self.track_table.setItem(row, 2, QTableWidgetItem(track.title))
            self._set_status_cell(row, track.status.value)

    def update_track_status(self, row: int, status: str) -> None:
        """Обновить только ячейку статуса (приходит из worker-потока)."""
        self._set_status_cell(row, status)

    def _set_status_cell(self, row: int, status: str) -> None:
        item = QTableWidgetItem(status)
        color = _STATUS_COLORS.get(status)
        if color:
            from PyQt6.QtGui import QColor
            item.setForeground(QColor(color))
        self.track_table.setItem(row, 3, item)

    def set_now_playing(self, index: int, name: str) -> None:
        """Показать текущий трек и подсветить строку."""
        self.now_playing.setText(f"▶ Сейчас играет: {name}")
        self.track_table.selectRow(index)

    def set_progress_range(self, duration_ms: int) -> None:
        """Установить диапазон прогресс-слайдера по длительности трека."""
        self.progress_slider.setRange(0, duration_ms)

    def update_progress(self, position_ms: int) -> None:
        """Обновить позицию прогресс-слайдера (если его не тащит пользователь)."""
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setValue(position_ms)

    def ask_open_json(self) -> str | None:
        """Открыть диалог выбора JSON-файла Telegram."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Выберите JSON-экспорт Telegram", "", "JSON files (*.json)"
        )
        return path or None
