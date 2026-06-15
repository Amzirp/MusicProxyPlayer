"""
connection_manager.py — ядро системы обхода блокировок (Dual-Stack маршрутизация).

═══════════════════════════════════════════════════════════════════════════════
 КАК ИМЕННО ЭТОТ МОДУЛЬ ОБХОДИТ БЛОКИРОВКИ — честная техническая модель
═══════════════════════════════════════════════════════════════════════════════

РКН и провайдеры применяют несколько независимых механизмов. Прокси закрывает
их в разной степени — важно не путать уровни:

1) IP-блокировка и РЕГИОНАЛЬНЫЕ ограничения (geo-block).
   Провайдер режет трафик к конкретным IP, либо сам сервис (YouTube) отдаёт
   «недоступно в вашей стране».
   → Прокси МЕНЯЕТ исходящий IP: наружу мы идём с адреса прокси-сервера.
     • Для провайдера мы коннектимся не к заблокированному IP, а к IP прокси.
     • Для YouTube наш «гражданский» IP — это страна прокси, поэтому
       region-lock снимается, если прокси в разрешённом регионе.
   Это работает с ЛЮБЫМ прокси (даже нешифрованным HTTP/SOCKS), потому что
   суть — подмена внешнего IP, а не сокрытие содержимого.

2) DPI по SNI (Server Name Indication).
   В TLS ClientHello имя домена (youtube.com) по умолчанию передаётся ОТКРЫТО.
   DPI на узле провайдера читает SNI и рвёт соединение по «плохому» имени.
   → Здесь важна ТОНКОСТЬ: обычный SOCKS5/HTTP-прокси НЕ шифрует туннель, и если
     DPI стоит на участке «вы → прокси», он всё ещё может увидеть SNI.
     Поэтому SNI-DPI по-настоящему закрывает только ШИФРУЮЩИЙ туннель:
       • Tor (дефолт 127.0.0.1:9050) — трафик до входного узла зашифрован,
         провайдер видит лишь «шум» к Tor, а не SNI youtube.
       • SOCKS5/HTTPS-прокси, поднятый поверх TLS (stunnel, shadowsocks и т.п.).
   Именно поэтому НЕ НУЖНА фрагментация ClientHello в коде (как в GoodbyeDPI/
   zapret): мы не «разрезаем» пакет, чтобы спрятать SNI от DPI — мы вообще не
   выпускаем SNI в открытый сегмент сети, упаковав его в шифрованный туннель.

3) DNS-спуфинг.
   Провайдер подменяет DNS-ответ для домена.
   → Решается двумя способами, оба задействованы в проекте:
     • socks5h:// (буква h) — резолвинг имени выполняет ПРОКСИ, а не наш ПК,
       поэтому подменённый локальный DNS не участвует.
     • utils/dns_cache.py — резолвинг через внешний 1.1.1.1/8.8.8.8 в обход
       провайдерского DNS, с кэшем на TTL=300с.

Стратегия Dual-Stack: сначала пробуем ПРЯМОЕ соединение (быстро, без накладных
расходов прокси). Только если оно падает с «сигнатурой блокировки»
(403 / 429 / ConnectionError / Timeout / SSL WRONG_VERSION_NUMBER — типичный
артефакт DPI, который подсовывает RST/мусор вместо корректного TLS), —
переключаемся на прокси. Это бережёт скорость на незаблокированных ресурсах.
"""
from __future__ import annotations

import logging

import requests

from models.proxy_config import ProxyConfig
from utils import user_agents

logger = logging.getLogger(__name__)

# Сетевые сигнатуры, по которым делаем вывод «вероятна блокировка → нужен прокси».
_BLOCK_HTTP_CODES = {403, 429, 451}  # 451 = «недоступно по юридическим причинам»
_BLOCK_ERROR_MARKERS = (
    "wrong_version_number",  # DPI вернул не-TLS мусор → SSL: WRONG_VERSION_NUMBER
    "connection aborted",
    "connection reset",
    "timed out",
    "failed to establish a new connection",
)


class ConnectionManager:
    """
    Менеджер сетевых маршрутов с автоматическим фолбэком на прокси.

    Использование::

        cm = ConnectionManager(".env")
        route = cm.get_route("https://www.youtube.com")
        if route["proxy"]:
            ...  # передать route["proxy"] в yt-dlp / requests
    """

    def __init__(self, env_path: str = ".env") -> None:
        self.config: ProxyConfig = ProxyConfig.from_env(env_path)
        self._current_ua: str = user_agents.random_desktop_ua()
        logger.info(
            "ConnectionManager инициализирован. Прокси: %s (configured=%s)",
            self.config.proxy_url if self.config.is_configured else "—",
            self.config.is_configured,
        )

    # ── User-Agent ──────────────────────────────────────────────────────────
    def rotate_user_agent(self) -> str:
        """
        Выбрать новый случайный User-Agent и запомнить его.

        Меняем UA перед потенциально «шумными» сериями запросов, чтобы не
        ловить 429/403 от анти-бот эвристик. UA не влияет на DPI/IP — это
        прикладной уровень (см. utils/user_agents.py).
        """
        self._current_ua = user_agents.random_desktop_ua()
        return self._current_ua

    @property
    def headers(self) -> dict[str, str]:
        """Базовые заголовки с текущим User-Agent."""
        return {
            "User-Agent": self._current_ua,
            "Accept-Language": "ru,en;q=0.9",
        }

    # ── Пробы соединения ────────────────────────────────────────────────────
    def _try_direct(self, url: str, timeout: int | None = None) -> tuple[bool, str]:
        """
        Попытка ПРЯМОГО соединения (без прокси).

        :returns: (успех, текст_ошибки). При успехе текст пустой.
        """
        timeout = timeout or self.config.direct_timeout
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                timeout=timeout,
                allow_redirects=True,
            )
            if resp.status_code in _BLOCK_HTTP_CODES:
                # Код-сигнатура блокировки/лимита — считаем прямой путь неудачным.
                return False, f"http_{resp.status_code}"
            return True, ""
        except requests.exceptions.SSLError as exc:
            # WRONG_VERSION_NUMBER — классический след DPI: вместо TLS приходит
            # подделанный/обрезанный ответ, и SSL-стек не может его разобрать.
            return False, f"ssl_error: {exc}".lower()
        except requests.exceptions.ConnectionError as exc:
            return False, f"connection_error: {exc}".lower()
        except requests.exceptions.Timeout as exc:
            return False, f"timeout: {exc}".lower()
        except requests.exceptions.RequestException as exc:
            return False, f"request_error: {exc}".lower()

    def _try_proxy(self, url: str, proxy_url: str) -> tuple[bool, str]:
        """
        Попытка соединения ЧЕРЕЗ прокси.

        Прокси указывается одинаково для http и https, requests сам выберет
        нужный по схеме URL. Для socks5h резолвинг DNS уходит на сторону прокси.

        :returns: (успех, текст_ошибки).
        """
        proxies = {"http": proxy_url, "https": proxy_url}
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                proxies=proxies,
                timeout=self.config.direct_timeout + 10,  # прокси медленнее
                allow_redirects=True,
            )
            if resp.status_code in _BLOCK_HTTP_CODES:
                return False, f"http_{resp.status_code}"
            return True, ""
        except requests.exceptions.RequestException as exc:
            return False, f"proxy_error: {exc}".lower()

    # ── Принятие решения о маршруте ─────────────────────────────────────────
    @staticmethod
    def _looks_like_block(error_msg: str) -> bool:
        """
        Эвристика: похожа ли ошибка на блокировку (а не на «сайт просто лежит»).

        Распознаём HTTP 403/429/451 и характерные строки DPI/обрыва соединения.
        """
        if any(f"http_{code}" in error_msg for code in _BLOCK_HTTP_CODES):
            return True
        return any(marker in error_msg for marker in _BLOCK_ERROR_MARKERS)

    def get_route(self, url: str) -> dict[str, object]:
        """
        Главный метод: вернуть рабочий маршрут до ``url``.

        Алгоритм Dual-Stack:
          1. Пробуем прямое соединение.
          2. Если упало с сигнатурой блокировки и прокси настроен — пробуем прокси.

        :returns: словарь вида
            {"proxy": "socks5h://..." | None, "used_fallback": bool, "ok": bool}
        ``proxy`` затем передаётся в yt-dlp (флаг --proxy) и requests.
        """
        self.rotate_user_agent()

        direct_ok, direct_err = self._try_direct(url)
        if direct_ok:
            logger.info("Прямое соединение OK: %s", url)
            return {"proxy": None, "used_fallback": False, "ok": True}

        logger.warning("Прямое соединение не удалось (%s): %s", direct_err, url)

        if not self._looks_like_block(direct_err):
            # Ошибка не похожа на блокировку — прокси, скорее всего, не поможет.
            return {"proxy": None, "used_fallback": False, "ok": False}

        if not self.config.is_configured:
            logger.error("Похоже на блокировку, но прокси не настроен в .env")
            return {"proxy": None, "used_fallback": False, "ok": False}

        proxy_url = self.config.proxy_url
        logger.info("Сигнатура блокировки → пробуем прокси: %s", proxy_url)
        proxy_ok, proxy_err = self._try_proxy(url, proxy_url)
        if proxy_ok:
            logger.info("Прокси-соединение OK: %s", url)
            return {"proxy": proxy_url, "used_fallback": True, "ok": True}

        logger.error("Прокси тоже не сработал (%s): %s", proxy_err, url)
        return {"proxy": proxy_url, "used_fallback": True, "ok": False}

    def get_working_route(self, url: str) -> tuple[str | None, bool]:
        """
        Совместимый с ТЗ интерфейс: вернуть кортеж (proxy_or_none, success).

        Тонкая обёртка над :meth:`get_route`.
        """
        route = self.get_route(url)
        return route["proxy"], bool(route["ok"])  # type: ignore[return-value]
