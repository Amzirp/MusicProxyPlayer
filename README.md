# 🎵 MusicProxyPlayer

Десктопный аудиоплеер с **автоматическим обходом блокировок** (региональные
ограничения и DPI) через встроенный Dual-Stack proxy-менеджер. Импортирует
плейлисты из Яндекс.Музыки (публичный шаринг) и JSON-экспорта Telegram, находит
аудио на YouTube через `yt-dlp` и проигрывает его.

> ⚠️ **Легальная оговорка.** Инструмент предназначен для доступа к **легально
> доступному** контенту и личного использования. Обход блокировок — это про
> свободу доступа к информации, но скачивание защищённых авторским правом
> материалов регулируется законами вашей страны и условиями сервисов
> (YouTube ToS и т.д.). Используйте ответственно.

## Архитектура (MVP — Model-View-Presenter)

```
music_player/  (MusicProxyPlayer)
├── models/
│   ├── track.py            # Track dataclass + TrackStatus
│   ├── playlist_model.py   # SQLite-хранилище/кэш плейлиста
│   └── proxy_config.py     # ProxyConfig dataclass из .env
├── views/
│   └── main_window.py      # PyQt6, только UI
├── presenters/
│   ├── player_presenter.py    # QMediaPlayer: play/pause/stop/seek/volume
│   └── download_presenter.py  # парсинг + фоновая загрузка в QThread
├── services/
│   ├── connection_manager.py  # ⚠️ ядро обхода блокировок (Dual-Stack)
│   ├── yt_downloader.py        # yt-dlp с фолбэком на прокси
│   ├── yandex_parser.py        # парсинг Яндекс.Музыки
│   └── telegram_parser.py      # парсинг Telegram JSON
├── utils/
│   ├── user_agents.py      # ротация User-Agent
│   ├── dns_cache.py        # кэш DNS через dnspython (обход DNS-спуфинга)
│   └── logger.py           # логирование в файлы
├── .env.example
└── main.py
```

## Как работает обход блокировок (коротко)

| Механизм блокировки | Что делает приложение |
|---------------------|------------------------|
| IP-блок / region-lock | Прокси меняет исходящий IP (трафик идёт с адреса прокси) |
| DPI по SNI | Шифрованный туннель (Tor :9050) прячет SNI — фрагментация пакетов не нужна |
| DNS-спуфинг | `socks5h` (резолв на стороне прокси) + внешний DNS 1.1.1.1 с кэшем TTL=300 |
| Анти-бот 403/429 | Ротация реальных User-Agent |

Стратегия **Dual-Stack**: сначала прямое соединение (быстро), при сигнатуре
блокировки (403/429/Timeout/`SSL: WRONG_VERSION_NUMBER`) — автоматический
фолбэк на прокси. Подробные комментарии — в `services/connection_manager.py`.

## Установка

```bash
python -m venv venv
venv\Scripts\activate            # Windows
pip install -r requirements.txt
copy .env.example .env           # и при необходимости отредактируйте

# Нужен FFmpeg в PATH (для перекодирования в MP3) и, для обхода DPI по SNI,
# запущенный Tor (слушает SOCKS на 127.0.0.1:9050).
python main.py
```

## Сборка в один .exe (PyInstaller)

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name MusicProxyPlayer ^
  --add-data ".env.example;." main.py
```

`.exe` появится в `dist/`. Положите рядом `.env` и (по желанию) `ffmpeg.exe`.

## Лицензия

MIT — см. [LICENSE](LICENSE).
