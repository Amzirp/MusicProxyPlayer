"""
Кэширующий DNS-резолвер на базе dnspython.

Роль DNS-кэша в обходе блокировок
---------------------------------
РКН активно применяет ДВА механизма, связанных с DNS:

1. DNS-спуфинг / подмена ответов. Провайдер перехватывает UDP/53 и возвращает
   фейковый IP (заглушку) для заблокированного домена. Если резолвить домен
   через системный (провайдерский) DNS, мы получим «отравленный» ответ ещё до
   того, как дойдём до прокси.
   → Решение: резолвим имена через ВНЕШНИЙ доверенный резолвер (1.1.1.1 / 8.8.8.8)
     напрямую средствами dnspython, минуя системный stub-resolver провайдера.

2. Частые DNS-запросы — лишний шум и лишняя точка перехвата.
   → Решение: кэшируем (host -> ip) на TTL (по умолчанию 300 секунд). Это снижает
     число запросов к резолверу и ускоряет повторные обращения к тем же хостам
     (api.music.yandex.net, youtube.com, googlevideo.com и т.д.).

Замечание о честных границах: этот кэш убирает зависимость от ПРОВАЙДЕРСКОГО DNS,
но сам по себе не шифрует SNI. От SNI-DPI защищает именно шифрованный туннель
(Tor/прокси) — см. connection_manager.py.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import dns.resolver

logger = logging.getLogger(__name__)


@dataclass
class _CacheItem:
    """Запись кэша: IP-адрес и момент истечения срока годности."""

    ip: str
    expires_at: float


@dataclass
class DNSCache:
    """
    Потокобезопасный-достаточный (GIL) кэш DNS поверх внешнего резолвера.

    :param resolver_ip: IP внешнего DNS-сервера (обходит провайдерский DNS).
    :param ttl: время жизни записи кэша в секундах.
    """

    resolver_ip: str = "1.1.1.1"
    ttl: int = 300
    _cache: dict[str, _CacheItem] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._resolver = dns.resolver.Resolver(configure=False)
        # Принудительно используем внешний резолвер вместо системного.
        self._resolver.nameservers = [self.resolver_ip]
        self._resolver.lifetime = 5.0

    def resolve(self, hostname: str) -> str | None:
        """
        Вернуть IPv4 для hostname, используя кэш и внешний резолвер.

        При сетевой ошибке возвращает None — вызывающий код может откатиться
        на обычный системный резолвинг.
        """
        now = time.time()
        item = self._cache.get(hostname)
        if item and item.expires_at > now:
            logger.debug("DNS cache HIT: %s -> %s", hostname, item.ip)
            return item.ip

        try:
            answer = self._resolver.resolve(hostname, "A")
            ip = answer[0].to_text()
            self._cache[hostname] = _CacheItem(ip=ip, expires_at=now + self.ttl)
            logger.debug("DNS cache MISS: resolved %s -> %s via %s",
                         hostname, ip, self.resolver_ip)
            return ip
        except Exception as exc:  # noqa: BLE001 — диагностика любой DNS-ошибки
            logger.warning("DNS resolve failed for %s: %s", hostname, exc)
            return None

    def clear(self) -> None:
        """Полностью очистить кэш (например, при смене сети)."""
        self._cache.clear()
