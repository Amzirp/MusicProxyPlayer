"""
Пул User-Agent строк и функции их ротации.

Зачем ротация User-Agent в контексте обхода блокировок
------------------------------------------------------
User-Agent — это НЕ средство обхода DPI на сетевом уровне. Он работает на
уровне приложения (HTTP-заголовок) и решает две прикладные задачи:

1. Анти-fingerprinting / анти-rate-limit. Сайты (включая YouTube и неофициальные
   эндпоинты Яндекс.Музыки) часто отдают 429 (Too Many Requests) или 403, если
   видят «подозрительный» или повторяющийся клиент. Случайный UA из набора
   реальных браузеров делает наши запросы похожими на обычный трафик и снижает
   вероятность срабатывания эвристик.

2. Эмуляция мобильного клиента. Для Яндекс.Музыки мобильный UID (iOS/Android)
   часто открывает доступ к более простым JSON-ответам, чем десктопная версия.

Важно: подмена UA не меняет ваш IP и не прячет SNI — за это отвечает прокси
(см. services/connection_manager.py).
"""
from __future__ import annotations

import random

# 10 актуальных строк Chrome на Windows (для обычных HTTP-запросов и yt-dlp).
DESKTOP_CHROME_AGENTS: list[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/117.0.0.0 Safari/537.36",
]

# Мобильные UA — для эмуляции клиента Яндекс.Музыки.
MOBILE_AGENTS: list[str] = [
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
]


def random_desktop_ua() -> str:
    """Вернуть случайный desktop-Chrome User-Agent."""
    return random.choice(DESKTOP_CHROME_AGENTS)


def random_mobile_ua() -> str:
    """Вернуть случайный мобильный User-Agent (для Яндекс.Музыки)."""
    return random.choice(MOBILE_AGENTS)
